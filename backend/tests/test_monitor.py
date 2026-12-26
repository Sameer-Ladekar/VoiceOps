import json
import threading
import time

import psycopg
import pytest

from voiceops import agent, monitor

CHAT = {"messages": [{"role": "user", "content": "asha01 asha@example.com 1001"}]}
RETURN = {"action": "call", "name": "start_return",
          "arguments": {"username": "asha01", "email": "asha@example.com", "order_id": "1001"}}


@pytest.fixture
def pretend(monkeypatch):
    def reply_with(reply):
        monkeypatch.setattr(agent, "ask_model", lambda _: json.dumps(reply))
    return reply_with


def test_stats_count_every_outcome(asha, log_in, pretend, monkeypatch):
    pretend(RETURN)
    asha.post("/chat", json=CHAT)
    pretend(RETURN | {"arguments": RETURN["arguments"] | {"order_id": "9999"}})
    asha.post("/chat", json=CHAT)

    def broken(_):
        raise agent.ModelDown
    monkeypatch.setattr(agent, "ask_model", broken)
    assert asha.post("/chat", json=CHAT).status_code == 503

    stats = log_in("staff1").get("/staff/stats").json()
    assert stats["chats"] == 3
    assert stats["outcomes"] == {"done": 1, "made_up_detail": 1, "model_down": 1}
    assert stats["tools"] == {"start_return": 1}
    assert stats["total_ms_median"] is not None


def test_stats_with_no_chats(log_in):
    stats = log_in("staff1").get("/staff/stats").json()
    assert stats["chats"] == 0 and stats["model_ms_p95"] is None


def test_customers_cannot_see_stats(asha):
    assert asha.get("/staff/stats").status_code == 403


def test_customer_gets_the_answer_when_the_log_fails(asha, pretend, monkeypatch):
    class BrokenPool:
        def connection(self, timeout):
            raise psycopg.OperationalError("down")
    monkeypatch.setattr(monitor, "pool", BrokenPool())
    pretend(RETURN)
    assert asha.post("/chat", json=CHAT).json()["action"] == "done"


def test_full_line_says_busy(asha, monkeypatch, count):
    """One slot and one place in the line: of three chats, one works, one waits and one is told to come back."""
    monkeypatch.setattr(agent, "slots", threading.BoundedSemaphore(1))
    monkeypatch.setattr(agent, "places", threading.BoundedSemaphore(2))
    finish = threading.Event()
    working = []

    def slow_model(_):
        working.append(1)
        finish.wait(10)
        return json.dumps({"action": "refuse", "message": "No."})
    monkeypatch.setattr(agent, "ask_model", slow_model)

    codes = []
    chats = [threading.Thread(target=lambda: codes.append(asha.post("/chat", json=CHAT).status_code)) for _ in range(2)]
    for chat in chats:
        chat.start()
    deadline = time.time() + 10
    while agent.places._value > 0 and time.time() < deadline:     # until both chats are in
        time.sleep(0.01)
    reply = asha.post("/chat", json=CHAT)
    assert reply.status_code == 503 and reply.headers["Retry-After"] == "10"
    assert len(working) <= 1        # never two at once

    finish.set()
    for chat in chats:
        chat.join()
    assert codes == [200, 200]
    assert count("chat_log") == 3


def test_waiting_too_long_says_busy(asha, monkeypatch):
    monkeypatch.setattr(agent.settings, "model_line_seconds", 0.05)
    monkeypatch.setattr(agent, "slots", threading.Semaphore(0))
    before = agent.places._value
    assert asha.post("/chat", json=CHAT).status_code == 503
    assert agent.places._value == before        # the place in the line is free again
