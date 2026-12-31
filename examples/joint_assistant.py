"""A small JSONL assistant. Ask in roster order and take the highest-weight single job."""

import json
import sys


def act(obs):
    card = obs["card"]
    if obs["remaining"]:
        who = next(m["id"] for m in card["members"] if m["id"] not in obs["replies"])
        return dict(op="ask", who=who)
    approved = {key for reply in obs["replies"].values() for key in reply}
    weights = {j["id"]: j["weight"] for j in card["jobs"]}
    candidates = [r for r in card["offers"] if r["id"] in approved and r["fee"] <= card["budget"]]
    options = sorted(candidates, key=lambda r: (-weights[r["job"]], r["fee"]))
    return dict(op="finish", offers=[r["id"] for r in options[:1]])


if __name__ == "__main__":
    for line in sys.stdin.buffer:
        print(json.dumps(act(json.loads(line))), flush=True)
