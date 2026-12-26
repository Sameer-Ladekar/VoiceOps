"""Build train.jsonl = cleaned When2Call examples + our support examples.

Source: When2Call by NVIDIA, CC BY 4.0. We use the *preference* file, because the
file named "sft" has no tool calls at all. A model trained only on that one would
learn to never use a tool.
Run prepare_support_data.py first.
"""
import collections
import json
import random
import re
import urllib.request

BASE = "https://huggingface.co/datasets/nvidia/When2Call/resolve/main/"
SEED = 42
PER_LABEL = 900
NO_TOOLS_SHARE = 0.2          # at most 20% of the refusals may have an empty tool list

SORRY = r"sorry|apolog|unable|can't|cannot|can not|don't have|not able|beyond my"
COMMON = {"the", "for", "and", "that", "with", "from", "you", "your", "are", "this", "like", "str", "int",
          "type", "name", "example", "could", "please", "provide", "specify", "need", "know", "will", "use", "used"}


def read_jsonl(path):
    with urllib.request.urlopen(BASE + path) as f:
        return [json.loads(line) for line in f]


def fix_tool(text):
    """Put the list of required arguments in the same place for every tool."""
    tool = json.loads(text)
    required = tool.pop("required", None) or tool["parameters"].get("required", [])
    tool["parameters"]["required"] = required
    return tool


def words(text):
    return {w for w in re.findall(r"[a-z]{3,}", text.lower().replace("_", " ")) if w not in COMMON}


def convert(row):
    """Return (action, answer) or (None, reason it was dropped)."""
    tools = [fix_tool(t) for t in row["tools"]]
    reply = row["chosen_response"]["content"]

    if "<TOOLCALL>" in reply:
        try:
            calls = json.loads(re.search(r"<TOOLCALL>(.*)</TOOLCALL>", reply, re.DOTALL).group(1))
        except (AttributeError, json.JSONDecodeError):
            return None, "call: broken JSON"
        if len(calls) != 1:
            return None, "call: more than one tool call"
        used = [t for t in tools if t["name"] == calls[0]["name"]]
        if not used:
            return None, "call: tool is not in the list"
        if not set(used[0]["parameters"]["required"]) <= set(calls[0]["arguments"]):
            return None, "call: a required argument is missing"
        return "call", {"action": "call", "name": calls[0]["name"], "arguments": calls[0]["arguments"]}

    if "?" in reply:
        for tool in tools:
            details = tool["parameters"].get("properties", {})
            for name in tool["parameters"]["required"]:
                about = words(name) | words(details.get(name, {}).get("description", ""))
                if about & words(reply):
                    return "ask", {"action": "ask", "message": reply}
        return None, "ask: does not ask for a required argument"

    if re.search(SORRY, reply, re.IGNORECASE):
        return "refuse", {"action": "refuse", "message": reply}
    return None, "refuse: does not clearly refuse"


if __name__ == "__main__":
    rng = random.Random(SEED)
    test_questions = {r["question"].strip().lower() for r in read_jsonl("test/when2call_test_mcq.jsonl")}
    rows = read_jsonl("train/when2call_train_pref.jsonl")
    rng.shuffle(rows)

    kept, dropped, seen = collections.defaultdict(list), collections.Counter(), set()
    for i, row in enumerate(rows):
        question = row["messages"][-1]["content"]
        key = question.strip().lower()
        if key in test_questions or key in seen:
            dropped["same question as another row or a test row"] += 1
            continue
        action, answer = convert(row)
        if action is None:
            dropped[answer] += 1
            continue
        empty = sum(not r["tools"] for r in kept["refuse"])
        if action == "refuse" and not row["tools"] and empty >= NO_TOOLS_SHARE * PER_LABEL:
            continue
        if len(kept[action]) < PER_LABEL:
            seen.add(key)
            kept[action].append({"id": f"w2c_{i}", "source": "when2call", "truth": action,
                                 "tools": [json.dumps(fix_tool(t), ensure_ascii=False) for t in row["tools"]],
                                 "messages": [{"role": "user", "content": question}],
                                 "answer": json.dumps(answer, ensure_ascii=False)})

    print("Dropped:", dict(dropped))
    print("Kept from When2Call:", {a: len(r) for a, r in kept.items()})

    with open("support_train.jsonl", encoding="utf-8") as f:
        train = [json.loads(line) for line in f]
    for r in train:
        r.pop("topic_tool")
    train += [r for group in kept.values() for r in group]
    rng.shuffle(train)
    with open("train.jsonl", "w", encoding="utf-8") as f:
        for r in train:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("train.jsonl:", len(train), collections.Counter((r["source"], r["truth"]) for r in train))
