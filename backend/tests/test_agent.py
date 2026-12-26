"""These tests use a pretend model, so they check our code and not how clever the model is."""
import json

import httpx2
import pytest

from voiceops import agent

DETAILS = {"username": "asha01", "email": "asha@example.com", "order_id": "1001"}
CHAT = [{"role": "user", "content": "I want to return my order"},
        {"role": "assistant", "content": "Your username, email and order number?"},
        {"role": "user", "content": "Asha01, asha@example.com, order 1001"}]


@pytest.fixture
def say(asha, monkeypatch):
    """Send CHAT to the API while the pretend model gives this reply."""
    def send(reply, messages=CHAT):
        monkeypatch.setattr(agent, "ask_model", lambda _: reply if isinstance(reply, str) else json.dumps(reply))
        return asha.post("/chat", json={"messages": messages}).json()
    return send


def call(name="start_return", **changes):
    return {"action": "call", "name": name, "arguments": DETAILS | changes}


def test_return_from_chat(say, count):
    reply = say(call())
    assert reply["action"] == "done"
    assert reply["message"] == "The refund of ₹2,499.00 for order 1001 is requested."
    assert count("refunds") == 1


def test_ask_and_refuse_change_nothing(say, count):
    assert say({"action": "ask", "message": "Which order?"})["message"] == "Which order?"
    assert say({"action": "refuse", "message": "I can't do that."})["action"] == "refuse"
    assert count("refunds") == 0


@pytest.mark.parametrize("value", ["1004", None, "", 1001])
def test_made_up_detail_is_asked_for(say, count, value):
    reply = say(call(order_id=value))
    assert reply["action"] == "ask" and "order id" in reply["message"]
    assert count("refunds") == 0


def test_detail_only_the_assistant_said_does_not_count(say, count):
    chat = [{"role": "assistant", "content": "asha01 asha@example.com 1001"}, {"role": "user", "content": "Return it"}]
    assert say(call(), chat)["action"] == "ask"
    assert count("refunds") == 0


@pytest.mark.parametrize("reply", ["hello", "[]", '{"action": "call"}', '{"action": "ask"}', '{"action": "dance"}'])
def test_broken_reply_is_handled(say, reply):
    assert say(reply)["action"] == "ask"


def test_store_rules_still_apply(say):
    chat = CHAT + [{"role": "user", "content": "Sorry, I mean 1002"}]
    reply = say(call(order_id="1002"), chat)
    assert reply["action"] == "failed" and "not been delivered" in reply["message"]
    assert say(call(name="delete_everything"))["action"] == "failed"


@pytest.mark.parametrize("failures, status", [(1, 200), (2, 503)])
def test_model_server_problem(asha, monkeypatch, failures, status):
    """One failure is tried again. After two, the customer gets a clear message."""
    calls = []

    def post(url, **_):
        calls.append(url)
        if len(calls) <= failures:
            raise httpx2.ConnectError("down")
        content = json.dumps({"action": "refuse", "message": "No."})
        return httpx2.Response(200, json={"choices": [{"message": {"content": content}}]}, request=httpx2.Request("POST", url))

    monkeypatch.setattr(agent.httpx2, "post", post)
    assert asha.post("/chat", json={"messages": CHAT}).status_code == status
    assert len(calls) == 2
