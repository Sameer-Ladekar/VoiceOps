import json
from concurrent.futures import ThreadPoolExecutor

import pytest
import redis

from voiceops import agent, limits
from voiceops.settings import settings

CHAT = {"messages": [{"role": "user", "content": "hi"}]}


@pytest.fixture(autouse=True)
def pretend_model(monkeypatch):
    monkeypatch.setattr(agent, "ask_model", lambda _: json.dumps({"action": "refuse", "message": "No."}))


def test_chat_limit_is_exact_and_per_customer(asha, meera):
    extra = 5
    with ThreadPoolExecutor(10) as threads:
        replies = list(threads.map(lambda _: asha.post("/chat", json=CHAT), range(settings.chats_per_minute + extra)))
    refused = [r for r in replies if r.status_code == 429]
    assert len(refused) == extra
    assert 1 <= int(refused[0].headers["Retry-After"]) <= 60
    assert meera.post("/chat", json=CHAT).status_code == 200     # another customer is not affected


def test_password_guessing_is_stopped(client):
    guess = {"username": "asha01", "password": "wrong"}
    codes = [client.post("/login", json=guess).status_code for _ in range(settings.logins_per_minute + 1)]
    assert codes == [401] * settings.logins_per_minute + [429]


def test_store_still_works_when_redis_is_down(asha, monkeypatch):
    monkeypatch.setattr(limits, "counter", redis.Redis(port=1, socket_connect_timeout=0.2))
    assert asha.post("/chat", json=CHAT).status_code == 200
