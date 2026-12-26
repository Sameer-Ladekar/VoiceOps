"""Turn real online-store support chats into call / ask / refuse examples.

Source: ABCD (Action-Based Conversations Dataset) by ASAPP, MIT licence.
Its chats are between two people: one plays the customer, one the support agent.

How each label is made (no AI model writes or labels anything):
  call    the moment the human agent acted, and the customer had typed every required detail
  ask     an earlier moment in a chat, when a detail was missing and the human agent asked for it
  refuse  the same kind of chat, but the tool that could solve it is not in the list
"""
import gzip
import json
import random
import re
import urllib.request

URL = "https://raw.githubusercontent.com/asappresearch/abcd/master/data/abcd_v1.1.json.gz"
SEED = 42

PURCHASE = ["username", "email", "order_id"]
ACCOUNT = ["customer_name", "account_id", "order_id"]

# tool name: (what it does, required details, chat topics it solves, words that show the topic, group)
TOOLS = {
    "start_return": ("Start the return or refund of an item the customer bought.", PURCHASE,
                     ["return_size", "return_stain", "return_color", "refund_initiate"],
                     r"return|refund|send .*back|money back", "refunds"),
    "check_refund_status": ("Check or update a refund that was already requested.", PURCHASE,
                            ["refund_status", "refund_update"], r"refund", "refunds"),
    "dispute_charge": ("Report a wrong charge for a purchase the customer did not make or already returned.", PURCHASE,
                       ["mistimed_billing_never_bought", "mistimed_billing_already_returned"],
                       r"charge|bill|email|never bought|did ?n.?t (buy|order|purchase)", "refunds"),
    "find_missing_package": ("Trace a package that was sent but never arrived.", PURCHASE,
                             ["missing"], r"missing|never (arrived|came|got|received)|lost|not (arrived|received|here)|n.t (arrived|received|got|come|shown)", "shipping"),
    "extend_subscription": ("Give the customer more time to pay for a subscription.", ACCOUNT,
                            ["manage_extension"], r"exten|more time|late|postpone", "subscription"),
    "pay_subscription_bill": ("Take a payment for a subscription bill.", ACCOUNT,
                              ["manage_pay_bill"], r"\bpay", "subscription"),
    "check_subscription_bill": ("Look up the due date or the amount due for a subscription.", ACCOUNT,
                                ["status_due_date", "status_due_amount"], r"due|owe|how much|bill|when", "subscription"),
    "request_price_match": ("Ask for a lower price because the item was cheaper elsewhere or on another day.", ACCOUNT,
                            ["bad_price_competitor", "bad_price_yesterday"], r"price|cheap|cost|expensive", "pricing"),
}
DETAILS = {
    "username": "Username on the store account", "email": "Email address on the store account",
    "order_id": "ID of the order", "customer_name": "Full name of the customer",
    "account_id": "ID of the customer account",
}
ASK_WORDS = {"username": r"user ?name|user id", "email": r"e-?mail", "order_id": r"order (id|number|#|no)|orderid",
             "customer_name": r"\bname", "account_id": r"account (id|number|#)"}
REFUSE_TEXT = "Sorry, I can't do that with the tools I have."


def tool_json(name):
    description, required, *_ = TOOLS[name]
    return json.dumps({"name": name, "description": description, "parameters": {
        "type": "dict", "required": required,
        "properties": {d: {"type": "string", "description": DETAILS[d]} for d in required}}})


def find_tool(topic, action):
    """Which of our tools solves this chat?"""
    needed = {"validate-purchase": PURCHASE, "verify-identity": ACCOUNT}[action]
    for name, (_, required, topics, *_rest) in TOOLS.items():
        if topic in topics and required == needed:
            return name
    return None


def merge(turns):
    """Join messages sent one after another by the same person."""
    joined = []
    for speaker, text in turns:
        role = "user" if speaker == "customer" else "assistant"
        if joined and joined[-1]["role"] == role:
            joined[-1]["content"] += "\n" + text
        else:
            joined.append({"role": role, "content": text})
    return joined


def typed_by_customer(turns, value):
    """Return the detail exactly as the customer typed it, or None."""
    text = "\n".join(t for s, t in turns if s == "customer")
    hit = re.search(r"(?<!\w)" + re.escape(value) + r"(?![\w@])", text, re.IGNORECASE)
    return hit.group(0) if hit else None


def topic_is_clear(turns, name):
    text = " ".join(t for s, t in turns if s == "customer")
    return len(text.split()) >= 5 and re.search(TOOLS[name][3], text, re.IGNORECASE)


def moments(chat):
    """Find one possible 'call' moment and one possible 'ask' moment in a chat."""
    turns = []
    for (speaker, text), info in zip(chat["original"], chat["delexed"]):
        action, values = info["targets"][2], info["targets"][3]
        if speaker == "action" and action in ("validate-purchase", "verify-identity"):
            break
        if speaker != "action":
            turns.append((speaker, text))
    else:
        return None
    name = find_tool(chat["scenario"]["subflow"], action)
    if name is None:
        return None
    truth = {**chat["scenario"]["personal"], **chat["scenario"]["order"]}
    required = TOOLS[name][1]
    if any(not truth.get(d) for d in required) or {str(v).lower() for v in values} != {str(truth[d]).lower() for d in required}:
        return None                                   # the agent used other details, so skip this chat

    found = {"tool": name, "call": None, "ask": None}
    while turns and turns[-1][0] == "agent":          # drop small talk like "one moment please"
        turns.pop()
    typed = {d: typed_by_customer(turns, str(truth[d])) for d in required}
    if turns and all(typed.values()) and topic_is_clear(turns, name):
        found["call"] = (merge(turns), typed)

    # Every place where the customer has just spoken and the agent replies next
    asks = []
    for i in range(1, len(turns)):
        if turns[i - 1][0] == "customer" and turns[i][0] == "agent":
            before = turns[:i]
            reply = []
            for speaker, text in turns[i:]:
                if speaker != "agent":
                    break
                reply.append(text)
            reply = " ".join(reply)
            missing = [d for d in required if not typed_by_customer(before, str(truth[d]))]
            asked = [d for d in required if re.search(ASK_WORDS[d], reply, re.IGNORECASE)]
            if asked and set(asked) <= set(missing) and topic_is_clear(before, name) and len(reply) < 220:
                asks.append((merge(before), reply))
    if asks:
        found["ask"] = asks
    return found


def make_examples(chats, per_label, rng):
    chats = chats[:]
    rng.shuffle(chats)
    wanted = {"call": per_label, "ask": per_label, "refuse": per_label}
    examples = []
    for chat in chats:
        m = moments(chat)
        if m is None:
            continue
        possible = [a for a in ("call", "ask", "refuse") if wanted[a] > 0
                    and (m["call"] or m["ask"] if a == "refuse" else m[a])]
        if not possible:
            continue
        action = max(possible, key=lambda a: (wanted[a], rng.random()))    # keep the labels balanced
        name = m["tool"]
        others = [t for t in TOOLS if t != name]
        if action == "refuse":
            # Tools of the same group could partly solve the request, so leave them out
            others = [t for t in others if TOOLS[t][4] != TOOLS[name][4]]
            contexts = ([m["call"][0]] if m["call"] else []) + ([rng.choice(m["ask"])[0]] if m["ask"] else [])
            messages = rng.choice(contexts)
            answer = {"action": "refuse", "message": REFUSE_TEXT}
            tools = rng.sample(others, rng.randint(1, min(4, len(others))))
        elif action == "call":
            messages, typed = m["call"]
            answer = {"action": "call", "name": name, "arguments": typed}
            tools = [name] + rng.sample(others, rng.randint(0, 3))
        else:
            messages, reply = rng.choice(m["ask"])
            answer = {"action": "ask", "message": reply}
            tools = [name] + rng.sample(others, rng.randint(0, 3))
        rng.shuffle(tools)
        while messages and messages[0]["role"] == "assistant":             # start from the customer
            messages = messages[1:]
        examples.append({"id": f"abcd_{chat['convo_id']}", "source": "support", "truth": action, "topic_tool": name,
                         "tools": [tool_json(t) for t in tools], "messages": messages,
                         "answer": json.dumps(answer, ensure_ascii=False)})
        wanted[action] -= 1
        if not any(wanted.values()):
            break
    return examples


if __name__ == "__main__":
    raw = urllib.request.urlopen(URL).read()
    chats = json.loads(gzip.decompress(raw))
    # ABCD already splits its chats into train, dev and test, so no chat appears in two files
    for split, per_label in (("train", 400), ("dev", 50), ("test", 100)):
        rows = make_examples(chats[split], per_label, random.Random(SEED))
        with open(f"support_{split}.jsonl", "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(split, len(rows), {a: sum(r["truth"] == a for r in rows) for a in ("call", "ask", "refuse")})
