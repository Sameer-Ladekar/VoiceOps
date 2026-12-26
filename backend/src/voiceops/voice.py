"""Turn a voice recording into text. It runs on our own machine, so no recording leaves it."""
import io
import logging
import re
import threading
from functools import cache

from fastapi import HTTPException, Request

from voiceops.settings import settings

MAX_BYTES = 1_000_000       # about a minute in the browser's sound format
log = logging.getLogger("voiceops")
one_at_a_time = threading.Lock()


@cache
def load_model():
    """The first call downloads the model (about 145 MB). After that it stays in memory."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise HTTPException(503, "Voice is not installed. Run: uv sync --extra voice")
    try:
        return WhisperModel(settings.voice_model, device="cpu", compute_type="int8")
    except (OSError, RuntimeError, ValueError) as error:
        log.warning("Could not load the voice model: %s", error)
        raise HTTPException(503, "The voice model could not be loaded. Please type instead.")


async def read_recording(request: Request):
    """Read the recording in parts, so a huge upload is stopped early."""
    recording = b""
    async for part in request.stream():
        recording += part
        if len(recording) > MAX_BYTES:
            raise HTTPException(413, "The recording is too long. Please keep it under 30 seconds.")
    if not recording:
        raise HTTPException(422, "The recording is empty.")
    return recording


def read_sound(recording):
    """Turn the file into plain sound, and make a quiet recording louder."""
    from faster_whisper.audio import decode_audio
    sound = decode_audio(io.BytesIO(recording))
    loudest = abs(sound).max() if len(sound) else 0
    return sound * (0.9 / loudest) if loudest > 0.002 else sound       # below this it is only silence


def write_down(recording):
    with one_at_a_time:
        model = load_model()
        try:
            parts, _ = model.transcribe(read_sound(recording), language="en",
                                        vad_filter=True, vad_parameters={"threshold": 0.3},     # 0.5 misses quiet voices
                                        temperature=[0, 0.4], condition_on_previous_text=False)
            # When the sound is unclear, the model can repeat one word again and again. We leave that part out
            text = " ".join(part.text.strip() for part in parts if part.compression_ratio < 2.4)
        except (OSError, ValueError, IndexError) as error:
            log.warning("Could not read a recording: %s", type(error).__name__)
            raise HTTPException(422, "I could not read that recording. Please try again.")
    return tidy(text)


def tidy(text):
    """Write spoken numbers and email addresses the way people type them."""
    text = re.sub(r"\b\d(?:[ ,-]+\d\b){2,}", lambda digits: re.sub(r"\D", "", digits.group()), text)     # 1, 0, 0, 1 -> 1001
    text = re.sub(r"(\w) dot (com|in|org|net)\b", r"\1.\2", text, flags=re.IGNORECASE)
    return re.sub(r"\b([\w.]+) at ([\w-]+\.(?:com|in|org|net))\b", r"\1@\2", text, flags=re.IGNORECASE)
