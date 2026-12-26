import jwt
import pytest

from voiceops.db import pool
from voiceops.settings import settings

RETURN = {"username": "asha01", "email": "asha@example.com", "order_id": "1001"}


@pytest.mark.parametrize("username, password", [("asha01", "wrong"), ("asha@example.com", "wrong"), ("nobody", "practice-store"), ("nobody@example.com", "practice-store")])
def test_wrong_login_gets_the_same_answer(client, username, password):
    reply = client.post("/login", json={"username": username, "password": password})
    assert reply.status_code == 401 and reply.json()["detail"] == "Wrong username, email or password."


def test_customer_can_log_in_with_email(client):
    reply = client.post("/login", json={"username": "Asha@Example.com", "password": "practice-store"})
    assert reply.status_code == 200
    claims = jwt.decode(reply.json()["token"], settings.auth_secret, algorithms=["HS256"])
    with pool.connection() as conn:
        asha = conn.execute("SELECT id FROM customers WHERE username = 'asha01'").fetchone()
    assert claims["sub"] == str(asha["id"])


def test_password_is_not_stored(client):
    with pool.connection() as conn:
        hashes = [row["password_hash"] for row in conn.execute("SELECT password_hash FROM customers")]
    assert all("practice-store" not in h for h in hashes)


@pytest.mark.parametrize("path", ["/tools/start_return", "/chat", "/staff/cases/1/close"])
def test_login_is_needed(client, path):
    assert client.post(path, json=RETURN).status_code == 401


@pytest.mark.parametrize("claims, secret", [
    ({"sub": "1", "exp": 4102444800}, "someone-elses-secret-" * 3),     # signed by someone else
    ({"sub": "1", "exp": 1000000000}, None),                            # too old
    ({"sub": "1"}, None),                                               # never ends
    ({"sub": "9999", "exp": 4102444800}, None),                         # customer doesn't exist
])
def test_bad_token_is_refused(client, count, claims, secret):
    token = jwt.encode(claims, secret or settings.auth_secret, algorithm="HS256")
    reply = client.post("/tools/start_return", json=RETURN, headers={"Authorization": f"Bearer {token}"})
    assert reply.status_code == 401
    assert count("refunds") == 0


def test_only_staff_can_see_and_close_cases(asha, log_in):
    case_id = asha.post("/tools/dispute_charge", json=RETURN).json()["case_id"]
    assert asha.get("/staff/cases").status_code == 403
    assert asha.post(f"/staff/cases/{case_id}/close").status_code == 403

    staff = log_in("staff1")
    assert [case["case_id"] for case in staff.get("/staff/cases").json()] == [case_id]
    assert staff.post(f"/staff/cases/{case_id}/close").json()["status"] == "closed"
    assert staff.get("/staff/cases").json() == []
    assert staff.post("/staff/cases/999/close").status_code == 404
