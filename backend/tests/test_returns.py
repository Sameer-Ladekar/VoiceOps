from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from voiceops.db import pool

ASHA = {"username": "asha01", "email": "asha@example.com", "order_id": "1001"}
RETURN = "/tools/start_return"


def test_return_creates_a_refund(asha):
    refund = {"order_id": "1001", "refund_rupees": 2499.0, "status": "requested"}
    assert asha.post(RETURN, json=ASHA).json() == refund
    assert asha.post("/tools/check_refund_status", json=ASHA).json() == refund


def test_twenty_requests_at_once_create_one_refund(asha, count):
    with ThreadPoolExecutor(20) as threads:
        replies = list(threads.map(lambda _: asha.post(RETURN, json=ASHA), range(20)))
    assert {r.status_code for r in replies} == {200}
    assert count("refunds") == 1


def test_database_itself_blocks_a_second_refund(asha):
    """Even if someone breaks the Python code later, the UNIQUE rule still holds."""
    asha.post(RETURN, json=ASHA)
    with pytest.raises(psycopg.errors.UniqueViolation):
        with pool.connection() as conn:
            conn.execute("INSERT INTO refunds (order_id, amount_paise) VALUES ('1001', 249900)")


@pytest.mark.parametrize("wrong", [{"username": "ravi22"}, {"email": "ravi@example.com"}, {"order_id": "9999"}, {"order_id": "1004"}])
def test_wrong_details_all_get_the_same_answer(asha, count, wrong):
    reply = asha.post(RETURN, json=ASHA | wrong)
    assert reply.status_code == 404
    assert reply.json() == {"detail": "I can't find an order with these details."}
    assert count("refunds") == 0


def test_not_delivered_yet(asha, count):
    reply = asha.post(RETURN, json=ASHA | {"order_id": "1002"})
    assert reply.status_code == 409 and "not been delivered" in reply.json()["detail"]
    assert count("refunds") == 0


def test_too_late_to_return(log_in, count):
    reply = log_in("ravi22").post(RETURN, json={"username": "ravi22", "email": "ravi@example.com", "order_id": "1003"})
    assert reply.status_code == 409 and "30 days" in reply.json()["detail"]
    assert count("refunds") == 0


def test_no_refund_yet(asha):
    assert asha.post("/tools/check_refund_status", json=ASHA).status_code == 404
