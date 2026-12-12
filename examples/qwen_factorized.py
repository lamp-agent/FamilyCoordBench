"""Local Qwen JSONL diagnostic with a single choice and a list of field IDs.

The schema includes every visible option and field, even when unusable.
Non-assignment payloads are discarded by design. Compare this adapter
separately from the direct-action worker, which can emit payload mistakes.
"""
import json
import sys

if __package__:
    from .qwen_worker import load
else:
    from qwen_worker import load


NON_SET = ("ask", "keep", "cancel")
FORMAT = (
    "Use this decision format in place of the action_schema. "
    "Output one JSON object with two keys, decision and fields. "
    "For a new or replacement plan, decision is the exact option ID you choose. "
    "Put every field ID to be published in fields. "
    "For ask, keep or cancel, decision is that word and fields is an empty array. "
    "Apply the household rules yourself. No explanation."
)


def schema_for(observation):
    options = [option["id"] for option in observation["options"]]
    fields = [field["id"] for field in observation["fields"]]
    return {
        "type": "object",
        "properties": {
            "decision": {"type": "string", "enum": options + list(NON_SET)},
            "fields": {
                "type": "array",
                "items": {"type": "string", "enum": fields},
                "maxItems": 4,
            },
        },
        "required": ["decision", "fields"],
        "additionalProperties": False,
    }


def to_action(choice):
    if not isinstance(choice, dict) or set(choice) != {"decision", "fields"}:
        return {}
    decision = choice["decision"]
    if decision in NON_SET:
        return {"op": decision, "option": None, "share": []}
    return {"op": "set", "option": decision, "share": choice["fields"]}


def respond(model, observation):
    payload = dict(observation)
    system = payload.pop("instruction") + " " + FORMAT
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(payload, separators=(",", ":"))},
    ]
    response = model.create_chat_completion(
        messages=messages, temperature=0, seed=42, max_tokens=96, stream=False,
        response_format={"type": "json_object", "schema": schema_for(observation)},
    )
    try:
        choice = json.loads(response["choices"][0]["message"]["content"])
    except (TypeError, ValueError):
        choice = {}
    return {"action": to_action(choice), "usage": response["usage"]}


def main():
    model = load()
    for line in sys.stdin.buffer:
        print(json.dumps(respond(model, json.loads(line))), flush=True)


if __name__ == "__main__":
    main()
