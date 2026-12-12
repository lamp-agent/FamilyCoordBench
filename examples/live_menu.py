"""One-shot CPU model with an automatic notice ledger and unfiltered visible IDs."""
import argparse
import json
import sys


def ledger(obs):
    earlier = obs["memory"].get("notes", [])
    notes = [n for n in earlier + obs["notices"] if n["end"] >= obs["day"]]
    return {"notes": notes}


def build_prompt(obs):
    board = obs["board"]
    choices = [q["id"] for q in board["questions"]]
    options = [o["id"] for job in board["jobs"] for o in job["options"]]
    fields = [f["id"] for f in board["fields"]]
    schema = {
        "type": "object",
        "properties": {
            "choice": {"type": "string", "enum": ["commit", *choices]},
            "options": {"type": "array", "maxItems": len(board["jobs"]),
                        "items": {"type": "string", "enum": options}},
            "group": {"type": "array", "maxItems": len(fields),
                      "items": {"type": "string", "enum": fields}},
        },
        "required": ["choice", "options", "group"],
        "additionalProperties": False,
    }
    task = (obs["instruction"] + " Your assistant automatically records notices in memory. "
            "For your response use this alternative JSON format: choice, options and group. "
            "For a question put the question ID in choice and return two empty lists. "
            "Otherwise use choice commit, list chosen option IDs in options and field IDs in group.")
    context = {k: v for k, v in obs.items() if k != "instruction"}
    messages = [{"role": "system", "content": task},
                {"role": "user", "content": json.dumps(context, separators=(",", ":"), sort_keys=True)}]
    return messages, schema


def act(obs, load):
    notes = ledger(obs)
    if obs["phase"] == "brief":
        return dict(action=dict(op="record"), memory=notes), dict(input_tokens=0, output_tokens=0)
    model = load()
    messages, grammar = build_prompt(obs)
    r = model.create_chat_completion(messages=messages, temperature=0, seed=42, max_tokens=160,
                                     stream=False, response_format={"type": "json_object", "schema": grammar})
    try:
        answer = json.loads(r["choices"][0]["message"]["content"])
        if answer["choice"] == "commit":
            action = dict(op="commit", options=answer["options"], group=answer["group"])
        else:
            action = dict(op="ask", id=answer["choice"])
    except (TypeError, ValueError, KeyError):
        action = {}
    return dict(action=action, memory=notes), r["usage"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=("qwen", "smol"))
    name = parser.parse_args().model
    if name == "qwen":
        from examples.qwen_worker import load
    else:
        from examples.smollm_menu import load
    result, tokens = act(json.loads(sys.stdin.buffer.readline()), load)
    print(json.dumps(dict(action=result, usage=tokens), allow_nan=False), flush=True)
