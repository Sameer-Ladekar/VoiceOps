"""The agent: ask the fine-tuned model what to do, check its choice, then do it."""
import json
import threading
import time
from contextlib import contextmanager

import httpx2

from voiceops.monitor import save_chat
from voiceops.settings import settings
from voiceops.store import StoreError
from voiceops.tools import TOOLS, describe_tools, run_tool

# Word for word the instructions the model was trained with
RULES = """You are an assistant that can use the tools listed below.
Choose exactly one action and reply with one JSON object only.

1. A tool fits and the user gave every required argument:
{"action": "call", "name": "<tool name>", "arguments": {...}}

2. A tool fits but a required argument is missing. Never guess it:
{"action": "ask", "message": "<question to the user>"}

3. No tool can do what the user wants:
{"action": "refuse", "message": "<short explanation>"}

Tools:
"""
SYSTEM = {"role": "system", "content": RULES + "\n".join(describe_tools())}


class ModelDown(Exception):
    """The model server did not give a usable reply."""


class ModelBusy(Exception):
    """Too many chats are waiting for the model."""


# ---------- Waiting for the model ----------

slots = threading.BoundedSemaphore(settings.model_slots)
places = threading.BoundedSemaphore(settings.model_slots + settings.model_line)     # working + waiting


@contextmanager
def wait_for_slot():
    """Let a few chats use the model at once. A quick "busy" is better than a line that only grows."""
    if not places.acquire(blocking=False):
        raise ModelBusy
    try:
        if not slots.acquire(timeout=settings.model_line_seconds):
            raise ModelBusy
        try:
            yield
        finally:
            slots.release()
    finally:
        places.release()


# ---------- Talking to the model ----------

def ask_model(messages):
    """Return the model's reply as text. Try twice, because a short network problem is common."""
    request = {"model": settings.model_name, "messages": [SYSTEM] + messages, "temperature": 0, "max_tokens": 128}
    for last_try in (False, True):
        try:
            response = httpx2.post(f"{settings.model_url}/chat/completions", json=request, timeout=settings.model_timeout)
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"]
        except (httpx2.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
            if last_try:
                raise ModelDown from error


def read_choice(reply):
    """Turn the reply into a dictionary. Return None if it doesn't follow the format."""
    try:
        choice = json.loads(reply)
    except (TypeError, ValueError):
        return None
    if not isinstance(choice, dict):
        return None
    if choice.get("action") == "call" and isinstance(choice.get("name"), str) and isinstance(choice.get("arguments"), dict):
        return choice
    if choice.get("action") in ("ask", "refuse") and isinstance(choice.get("message"), str) and choice["message"].strip():
        return choice
    return None


# ---------- Checking the choice ----------

def squash(text):
    return "".join(text.lower().split())


def find_made_up_details(arguments, messages):
    """Return the names of details the customer never typed."""
    typed = squash(" ".join(m["content"] for m in messages if m["role"] == "user"))
    return [name for name, value in arguments.items()
            if not isinstance(value, str) or not squash(value) or squash(value) not in typed]


# ---------- The whole flow ----------

def reply_with(action, message, tool=None, result=None):
    return {"action": action, "message": message, "tool": tool, "result": result}


def milliseconds_since(started):
    return round((time.perf_counter() - started) * 1000)


def answer(customer_id, messages):
    """Answer the customer, and record what happened even if something breaks."""
    started = time.perf_counter()
    record = {"outcome": "error", "tool": None, "model_ms": None}
    try:
        return decide(customer_id, messages, record)
    except ModelDown:
        record["outcome"] = "model_down"
        raise
    except ModelBusy:
        record["outcome"] = "busy"
        raise
    finally:
        save_chat(customer_id, **record, total_ms=milliseconds_since(started))


def decide(customer_id, messages, record):
    started = time.perf_counter()
    with wait_for_slot():
        reply = ask_model(messages)
    record["model_ms"] = milliseconds_since(started)

    choice = read_choice(reply)
    if choice is None:
        record["outcome"] = "unreadable"
        return reply_with("ask", "Sorry, I didn't understand that. Can you say it in another way?")
    if choice["action"] != "call":
        record["outcome"] = choice["action"]
        return reply_with(choice["action"], choice["message"])

    made_up = find_made_up_details(choice["arguments"], messages)
    if made_up:
        record["outcome"] = "made_up_detail"
        return reply_with("ask", "Can you please give me your " + ", ".join(made_up).replace("_", " ") + "?")

    if choice["name"] in TOOLS:
        record["tool"] = choice["name"]
    try:
        result = run_tool(customer_id, choice["name"], choice["arguments"])
    except StoreError as error:
        record["outcome"] = "failed"
        return reply_with("failed", str(error), tool=choice["name"])
    record["outcome"] = "done"
    return reply_with("done", describe_result(choice["name"], result), tool=choice["name"], result=result)


def describe_result(tool, result):
    """Write the message to the customer from the store's own data, so the model can't get a number wrong."""
    order = result["order_id"]
    if tool in ("start_return", "check_refund_status"):
        return f"The refund of ₹{result['refund_rupees']:,.2f} for order {order} is {result['status']}."
    if tool in ("find_missing_package", "dispute_charge", "request_price_match"):
        return f"I opened case {result['case_id']} for order {order}. Our team will look at it."
    if result["amount_due_rupees"] == 0:
        return f"The bill for order {order} is paid."
    return f"₹{result['amount_due_rupees']:,.2f} is due on {result['due_date']} for order {order}."
