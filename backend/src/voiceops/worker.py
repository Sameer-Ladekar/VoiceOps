"""The worker: pays refunds in the background, so the customer doesn't wait for the payment company.

Run: uv run python -m voiceops.worker
"""
import logging
import time

import psycopg

from voiceops.db import create_tables, pool
from voiceops.settings import settings
from voiceops.store import open_case

log = logging.getLogger("voiceops")


def send_money(refund_id, amount_paise):
    """Pretend to call a payment company. No real money moves.

    A real one gets the refund id too. If the worker stops right after paying, the job runs again,
    and the payment company sees the same id and doesn't pay twice.
    """
    log.info("Paid refund %s: ₹%.2f", refund_id, amount_paise / 100)


def do_next_job():
    """Do one job that is due. Return False if there was nothing to do.

    FOR UPDATE locks the job and SKIP LOCKED makes other workers take a different one. If this worker
    crashes, the database drops the lock and the job is free again.
    """
    with pool.connection() as conn:
        job = conn.execute(
            """
            SELECT jobs.id, jobs.tries, jobs.refund_id, refunds.order_id, refunds.amount_paise
            FROM jobs JOIN refunds ON refunds.id = jobs.refund_id
            WHERE jobs.status = 'waiting' AND jobs.run_at <= now()
            ORDER BY jobs.run_at LIMIT 1
            FOR UPDATE OF jobs SKIP LOCKED
            """
        ).fetchone()
        if job is None:
            return False
        try:
            send_money(job["refund_id"], job["amount_paise"])
        except Exception as error:
            log.warning("Refund %s was not paid: %s", job["refund_id"], type(error).__name__)
            try_later_or_give_up(conn, job)
        else:
            conn.execute("UPDATE refunds SET status = 'paid' WHERE id = %s", (job["refund_id"],))
            conn.execute("UPDATE jobs SET status = 'done', tries = tries + 1 WHERE id = %s", (job["id"],))
    return True


def try_later_or_give_up(conn, job):
    """Wait longer after each failure. After the last try, a person in the store has to look at it."""
    tries = job["tries"] + 1
    if tries >= settings.job_tries:
        conn.execute("UPDATE jobs SET status = 'failed', tries = %s WHERE id = %s", (tries, job["id"]))
        open_case(conn, job["order_id"], "failed_refund")
        return
    wait = settings.job_wait_seconds * 2 ** (tries - 1)     # 10, 20, 40, 80 seconds
    conn.execute("UPDATE jobs SET tries = %s, run_at = now() + make_interval(secs => %s) WHERE id = %s", (tries, wait, job["id"]))


def work():
    while True:
        try:
            found = do_next_job()
        except psycopg.Error as error:      # a database problem must not stop the worker
            log.warning("Database problem: %s", type(error).__name__)
            found = False
        if not found:
            time.sleep(settings.worker_sleep_seconds)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    pool.open()
    create_tables()
    log.info("Waiting for jobs. Press Ctrl+C to stop.")
    try:
        work()
    except KeyboardInterrupt:
        log.info("Stopped.")
    finally:
        pool.close()
