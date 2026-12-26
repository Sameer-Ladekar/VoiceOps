from concurrent.futures import ThreadPoolExecutor

import pytest

from voiceops import worker
from voiceops.db import pool
from voiceops.settings import settings

ASHA = {"username": "asha01", "email": "asha@example.com", "order_id": "1001"}
MEERA = {"username": "meera7", "email": "meera@example.com", "order_id": "1004"}


@pytest.fixture
def paid(monkeypatch):
    """Collect the refunds that were paid."""
    paid = []
    monkeypatch.setattr(worker, "send_money", lambda refund_id, amount: paid.append(amount))
    return paid


@pytest.fixture
def payments_are_down(monkeypatch):
    def fail(refund_id, amount):
        raise ConnectionError
    monkeypatch.setattr(worker, "send_money", fail)


def start_return(customer, details):
    assert customer.post("/tools/start_return", json=details).status_code == 200


def refund_status(customer, details):
    return customer.post("/tools/check_refund_status", json=details).json()["status"]


def make_jobs_due():
    with pool.connection() as conn:
        conn.execute("UPDATE jobs SET run_at = now()")


def test_refund_is_paid_in_the_background(asha, paid):
    start_return(asha, ASHA)
    start_return(asha, ASHA)        # asking twice doesn't add a second job
    assert refund_status(asha, ASHA) == "requested"
    assert worker.do_next_job() is True
    assert refund_status(asha, ASHA) == "paid"
    assert worker.do_next_job() is False
    assert paid == [249900]


def test_many_workers_never_pay_twice(asha, meera, paid):
    start_return(asha, ASHA)
    start_return(meera, MEERA)
    with ThreadPoolExecutor(8) as threads:
        list(threads.map(lambda _: worker.do_next_job(), range(8)))
    while worker.do_next_job():     # in case every worker looked while the last job was locked
        pass
    assert sorted(paid) == [149900, 249900]


def test_failed_payment_waits_and_tries_again(asha, payments_are_down, monkeypatch):
    start_return(asha, ASHA)
    assert worker.do_next_job() is True
    assert worker.do_next_job() is False        # it is not due yet
    assert refund_status(asha, ASHA) == "requested"

    make_jobs_due()
    monkeypatch.setattr(worker, "send_money", lambda refund_id, amount: None)
    assert worker.do_next_job() is True
    assert refund_status(asha, ASHA) == "paid"


def test_staff_get_a_case_after_the_last_try(asha, log_in, payments_are_down):
    start_return(asha, ASHA)
    for _ in range(settings.job_tries):
        make_jobs_due()
        assert worker.do_next_job() is True
    make_jobs_due()
    assert worker.do_next_job() is False
    cases = log_in("staff1").get("/staff/cases").json()
    assert [(case["order_id"], case["kind"]) for case in cases] == [("1001", "failed_refund")]


def test_crash_in_the_middle_gives_the_job_back(asha, monkeypatch, paid):
    start_return(asha, ASHA)

    def crash(refund_id, amount):
        raise KeyboardInterrupt     # the worker was stopped while it was paying
    monkeypatch.setattr(worker, "send_money", crash)
    with pytest.raises(KeyboardInterrupt):
        worker.do_next_job()

    monkeypatch.setattr(worker, "send_money", lambda refund_id, amount: paid.append(amount))
    assert worker.do_next_job() is True
    assert paid == [249900]
