import sys
from types import SimpleNamespace

import pytest

from voiceops import voice


@pytest.fixture
def hear(monkeypatch):
    """Pretend that the voice model heard these parts."""
    def set_parts(*parts):
        parts = [SimpleNamespace(text=text, compression_ratio=ratio) for text, ratio in parts]
        model = SimpleNamespace(transcribe=lambda *_, **__: (parts, None))
        monkeypatch.setattr(voice, "load_model", lambda: model)
        monkeypatch.setattr(voice, "read_sound", lambda recording: recording)
    return set_parts


def test_recording_becomes_text(asha, hear):
    hear((" Order 1, 0, 0, 1.", 1.0), (" two two two two two two", 9.0))      # the second part is a repeating mistake
    assert asha.post("/voice", content=b"sound").json() == {"text": "Order 1001."}


@pytest.mark.parametrize("heard, written", [
    ("asha at example dot com", "asha@example.com"),
    ("asha at example.com, order 1-0-0-5", "asha@example.com, order 1005"),
    ("I bought 2 shirts at 5 pm", "I bought 2 shirts at 5 pm"),
    ("order 1001 and 1002", "order 1001 and 1002"),
])
def test_tidy(heard, written):
    assert voice.tidy(heard) == written


def test_missing_model_gives_a_clear_message(asha, monkeypatch):
    class BrokenModel:
        def __init__(self, *_, **__):
            raise OSError("no internet")
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=BrokenModel))
    reply = asha.post("/voice", content=b"sound")
    assert reply.status_code == 503 and "type instead" in reply.json()["detail"]


def test_bad_uploads(client, asha, hear):
    hear(("hello", 1.0))
    assert client.post("/voice", content=b"sound").status_code == 401
    assert asha.post("/voice", content=b"").status_code == 422
    assert asha.post("/voice", content=b"x" * (voice.MAX_BYTES + 1)).status_code == 413
