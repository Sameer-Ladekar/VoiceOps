"""Record what happened in every chat, so the store's staff can see if the agent is healthy."""
import logging

import psycopg

from voiceops.db import pool

log = logging.getLogger("voiceops")


def save_chat(customer_id, outcome, tool, model_ms, total_ms):
    """Save one row. If this fails, the customer still gets the answer."""
    try:
        with pool.connection(timeout=2) as conn:
            conn.execute(
                "INSERT INTO chat_log (customer_id, outcome, tool, model_ms, total_ms) VALUES (%s, %s, %s, %s, %s)",
                (customer_id, outcome, tool, model_ms, total_ms))
    except psycopg.Error as error:
        log.warning("Could not save the chat log: %s", type(error).__name__)


def get_stats(hours):
    """Numbers for the last hours. p95 = 95 of 100 chats were at least this fast."""
    recent = "FROM chat_log WHERE created_at > now() - make_interval(hours => %s)"
    with pool.connection() as conn:
        total = conn.execute(f"""
            SELECT count(*) AS chats,
                   percentile_disc(0.5) WITHIN GROUP (ORDER BY model_ms) AS model_ms_median,
                   percentile_disc(0.95) WITHIN GROUP (ORDER BY model_ms) AS model_ms_p95,
                   percentile_disc(0.5) WITHIN GROUP (ORDER BY total_ms) AS total_ms_median,
                   percentile_disc(0.95) WITHIN GROUP (ORDER BY total_ms) AS total_ms_p95
            {recent}""", (hours,)).fetchone()
        outcomes = conn.execute(f"SELECT outcome, count(*) AS n {recent} GROUP BY outcome ORDER BY n DESC", (hours,)).fetchall()
        tools = conn.execute(f"SELECT tool, count(*) AS n {recent} AND tool IS NOT NULL GROUP BY tool ORDER BY n DESC", (hours,)).fetchall()
    return {
        "hours": hours,
        **total,
        "outcomes": {row["outcome"]: row["n"] for row in outcomes},
        "tools": {row["tool"]: row["n"] for row in tools},
    }
