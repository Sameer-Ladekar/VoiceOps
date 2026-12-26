"""Set up the test database. The tests delete all data, so they never use DATABASE_URL."""
import os
import uuid

import pytest
from dotenv import load_dotenv

load_dotenv()
if not os.environ.get("TEST_DATABASE_URL"):
    pytest.exit("Set TEST_DATABASE_URL in .env first (see .env.example)", returncode=1)
if os.environ["TEST_DATABASE_URL"] == os.environ.get("DATABASE_URL"):
    pytest.exit("TEST_DATABASE_URL must be a different database, because the tests delete everything", returncode=1)
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ["AUTH_SECRET"] = "only-for-the-tests-" * 3

from fastapi.testclient import TestClient  # noqa: E402

from voiceops import limits  # noqa: E402
from voiceops.api import app  # noqa: E402
from voiceops.auth import hash_password  # noqa: E402
from voiceops.db import create_tables, drop_tables, pool  # noqa: E402
from voiceops.seed import PASSWORD, seed  # noqa: E402

PASSWORD_HASH = hash_password(PASSWORD)     # made once, because hashing is slow on purpose


@pytest.fixture(scope="session")
def client():
    """The API without a login."""
    with TestClient(app) as client:
        drop_tables()       # the tables may be from an older version of the code
        create_tables()
        yield client


@pytest.fixture(autouse=True)
def fresh_data(client):
    with pool.connection() as conn:
        conn.execute("TRUNCATE chat_log, jobs, cases, subscriptions, refunds, orders, customers RESTART IDENTITY")
        seed(conn, PASSWORD_HASH)


@pytest.fixture(autouse=True)
def fresh_limits(monkeypatch):
    """Every test counts under its own name, so it starts at zero. Redis deletes the counts after a minute."""
    monkeypatch.setattr(limits, "PREFIX", f"test:{uuid.uuid4()}")


@pytest.fixture(scope="session")
def log_in(client):
    """Return a client that is logged in. The ids are the same in every test, so one login is enough."""
    tokens = {}

    def as_user(username):
        if username not in tokens:
            reply = client.post("/login", json={"username": username, "password": PASSWORD})
            tokens[username] = reply.json()["token"]
        logged_in = TestClient(app)
        logged_in.headers["Authorization"] = f"Bearer {tokens[username]}"
        return logged_in
    return as_user


@pytest.fixture
def asha(log_in):
    return log_in("asha01")


@pytest.fixture
def meera(log_in):
    return log_in("meera7")


@pytest.fixture
def count():
    def count_rows(table):
        with pool.connection() as conn:
            return conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
    return count_rows
