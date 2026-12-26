"""Build train_v2.jsonl. It fixes one weakness of the first training file.

After the first training, the model was too careful on general questions: it used a
tool in only 46.5% of the cases where it should. Two likely reasons in the data:
  1. In 65% of our tool-call examples the customer typed every value word for word.
     In real questions the model often has to convert: "March 5, 2022" -> "2022-03-05".
  2. No question appeared twice, once with the right tool and once without it. So the
     model could decide from the question alone, without really reading the tools.
So this version adds more calls that need converting, and adds refusals made by taking
the right tool away from a question that had it.
Run prepare_support_data.py first.
"""
import collections
import json
import random

from prepare_training_data import convert, fix_tool, read_jsonl, words

SEED = 42
CALLS, ASKS, REFUSALS, TOOL_REMOVED = 1500, 1000, 550, 450
REFUSE_TEXT = "Sorry, I can't do that with the tools I have."


def has_guessed_value(question, answer, tool):
    """True if a required value is a placeholder, a made-up link or just the example value."""
    details = tool["parameters"].get("properties", {})
    for name in tool["parameters"]["required"]:
        value = str(answer["arguments"][name])
        if value.lower() in question.lower():
            continue
        if "<" in value or "http" in value or "example" in value.lower():
            return True
        if value.lower() == str(details.get(name, {}).get("default")).lower():
            return True
    return False


def similar(tool, used):
    """True if the two tool names share a word, for example get_forecast and hourlyforecast."""
    name = tool["name"].lower()
    return any(w in name for w in words(used["name"]) if len(w) > 3) or bool(words(tool["name"]) & words(used["name"]))


def example(row_id, action, tools, question, answer):
    return {"id": row_id, "source": "when2call", "truth": action, "tools": [json.dumps(t, ensure_ascii=False) for t in tools],
            "messages": [{"role": "user", "content": question}], "answer": json.dumps(answer, ensure_ascii=False)}


if __name__ == "__main__":
    rng = random.Random(SEED)
    test_questions = {r["question"].strip().lower() for r in read_jsonl("test/when2call_test_mcq.jsonl")}
    pool, removed, seen = collections.defaultdict(list), [], set()

    for i, row in enumerate(read_jsonl("train/when2call_train_pref.jsonl")):
        question = row["messages"][-1]["content"]
        key = question.strip().lower()
        action, answer = convert(row)
        if action is None or key in test_questions or key in seen:
            continue
        seen.add(key)
        tools = [fix_tool(t) for t in row["tools"]]
        kind = action
        if action == "call":
            used = next(t for t in tools if t["name"] == answer["name"])
            if has_guessed_value(question, answer, used):
                continue
            typed = all(str(v).lower() in question.lower() for v in answer["arguments"].values())
            kind = "call typed" if typed else "call converted"
            others = [t for t in tools if t is not used]
            if others and not any(similar(t, used) or similar(used, t) for t in others):
                removed.append(example(f"w2c_{i}_removed", "refuse", others, question, {"action": "refuse", "message": REFUSE_TEXT}))
        elif action == "refuse" and not tools:
            kind = "refuse no tools"
        pool[kind].append(example(f"w2c_{i}", action, tools, question, answer))

    print("Available:", {k: len(v) for k, v in pool.items()}, "tool removed:", len(removed))
    for rows in [*pool.values(), removed]:
        rng.shuffle(rows)

    converted = pool["call converted"][:CALLS]
    general = converted + pool["call typed"][:CALLS - len(converted)]
    general += pool["ask"][:ASKS]
    general += pool["refuse no tools"][:100] + pool["refuse"][:REFUSALS - 100] + removed[:TOOL_REMOVED]

    with open("support_train.jsonl", encoding="utf-8") as f:
        train = [json.loads(line) for line in f]
    for r in train:
        r.pop("topic_tool")
    train += general
    rng.shuffle(train)
    with open("train_v2.jsonl", "w", encoding="utf-8") as f:
        for r in train:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("train_v2.jsonl:", len(train), dict(collections.Counter((r["source"], r["truth"]) for r in train)))
