"""Database connection. A pool keeps a few connections open, because opening one is slow."""
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from voiceops.settings import settings

pool = ConnectionPool(
    settings.database_url,
    min_size=1,
    max_size=10,
    open=False,                                 # the API opens it when it starts
    check=ConnectionPool.check_connection,      # replace connections that the database has closed
    kwargs={"row_factory": dict_row, "connect_timeout": 5},     # rows as dictionaries, try the next address after 5 seconds
)


def create_tables():
    with pool.connection() as conn:
        conn.execute((Path(__file__).parent / "schema.sql").read_text(encoding="utf-8"))


def drop_tables():
    """Delete everything. Only for the practice data and the tests."""
    with pool.connection() as conn:
        conn.execute("DROP TABLE IF EXISTS chat_log, jobs, cases, subscriptions, refunds, orders, customers")
