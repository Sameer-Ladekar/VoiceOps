from datetime import date, timedelta

import pytest

from voiceops.tools import TOOLS

ASHA = {"username": "asha01", "email": "asha@example.com", "order_id": "1002"}
MEERA = {"customer_name": "Meera Shah", "account_id": "ACC300", "order_id": "1005"}


@pytest.mark.parametrize("empty", [None, "", "   "])
def test_empty_detail_is_refused(asha, count, empty):
    """The first fine-tuned model once called a tool with "email": null."""
    reply = asha.post("/tools/dispute_charge", json=ASHA | {"email": empty})
    assert reply.status_code == 422 and reply.json()["detail"] == "Missing or wrong details: email"
    assert count("cases") == 0


def test_missing_and_unknown_details_are_refused(asha):
    assert asha.post("/tools/start_return", json={"username": "asha01"}).status_code == 422
    assert asha.post("/tools/start_return", json=ASHA | {"amount": 99999}).status_code == 422


def test_unknown_tool(asha):
    assert asha.post("/tools/delete_everything", json={}).status_code == 404


@pytest.mark.parametrize("tool", ["find_missing_package", "dispute_charge"])
def test_case_is_opened_once(asha, count, tool):
    first, second = (asha.post(f"/tools/{tool}", json=ASHA) for _ in range(2))
    assert first.status_code == 200 and first.json() == second.json()
    assert count("cases") == 1


def test_price_match(meera):
    assert meera.post("/tools/request_price_match", json=MEERA).json()["kind"] == "price_match"


def test_bill_can_be_checked_extended_once_and_paid(meera):
    due = date.fromisoformat(meera.post("/tools/check_subscription_bill", json=MEERA).json()["due_date"])
    later = meera.post("/tools/extend_subscription", json=MEERA).json()
    assert date.fromisoformat(later["due_date"]) == due + timedelta(days=7)
    assert meera.post("/tools/extend_subscription", json=MEERA).status_code == 409

    assert meera.post("/tools/pay_subscription_bill", json=MEERA).json()["amount_due_rupees"] == 0
    assert "already paid" in meera.post("/tools/extend_subscription", json=MEERA).json()["detail"]


def test_order_that_is_not_a_subscription(meera):
    assert meera.post("/tools/check_subscription_bill", json=MEERA | {"order_id": "1004"}).status_code == 409


@pytest.mark.parametrize("tool", TOOLS)
def test_no_tool_works_on_another_customers_order(asha, count, tool):
    """Asha is logged in and knows every detail of Meera's order, but it still isn't hers."""
    meeras_purchase = {"username": "meera7", "email": "meera@example.com", "order_id": "1005"}
    details = meeras_purchase if "username" in TOOLS[tool][0].model_fields else MEERA
    assert asha.post(f"/tools/{tool}", json=details).status_code == 404
    assert count("cases") == count("refunds") == 0


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}
