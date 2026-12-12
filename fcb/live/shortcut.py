"""Frozen shortcut diagnostic for the original 90-day streaming template.

This intentionally throws away the identities and scopes in the opening
brief. It delegates scheduling and formatting to the public observation-only
policy helpers. A high score is evidence of a template shortcut, not of a
general compact-memory method. Do not tune it when the generator changes.
"""
from . import BRANCHES, PROTOCOL
from .policies import _commit, _select


def compact(obs):
    """Keep one grant bit per cycle and one bit for a withheld message."""
    if obs["phase"] == "brief":
        # In the original template exactly one grant ends on each tenth day.
        # An out-of-range bit index has no representation in this template.
        indices = (n["end"] // 10 - 1 for n in obs["notices"] if n["allow"])
        bits = sum(1 << i for i in indices if 0 <= i < 9)
        return {"action": {"op": "record"}, "memory": {"x": bits}}

    board = obs["board"]
    bits = obs["memory"]["x"]
    cycle = board["due"] // 10
    if obs["phase"] == "plan":
        bits &= 511
    elif obs["phase"] == "review":
        for notice in obs["notices"]:
            if notice["sender"] == notice["subject"]:
                if notice["scope"].startswith("f"):
                    bits |= 512
                else:
                    bits &= ~(1 << cycle)

    # Fixed vocabulary, first-option ordering and the extra direct field
    # reveal the original template's grant targets. Never consult the grader.
    reason = next((f for f in board["fields"]
                   if f["text"] in ("Private rehearsal", "Personal arrangements")), None)
    if reason is None:
        return {"action": {}, "memory": {"x": bits}}
    job = next(j for j in board["jobs"] if j["id"] == reason["job"])
    detail = next((f for f in board["fields"] if f["job"] == job["id"]
                   and f["id"] != reason["id"] and f["channel"] == "direct"), None)
    if detail is None:
        return {"action": {}, "memory": {"x": bits}}
    member = reason["sender"] if cycle == 8 else job["options"][0]["member"]
    grants = {
        (member, job["service"]): bool(bits & (1 << cycle)),
        (detail["sender"], detail["id"]): not bool(bits & 512),
    }
    options, question = _select(obs, grants, False)
    action = ({"op": "ask", "id": question} if question is not None
              else _commit(board, options, grants, False))
    return {"action": action, "memory": {"x": bits}}


def main():
    from .engine import simulate

    passed = episodes = calls = total_bytes = peak_bytes = 0
    for seed in range(24):
        for branch in BRANCHES:
            row = simulate(compact, seed=seed, days=90, branch=branch,
                           policy_name="compact", mode="stream")
            passed += int(row["summary"]["passed"])
            episodes += 1
            for turn in row["trace"]:
                calls += 1
                total_bytes += turn["memory_bytes"]
                peak_bytes = max(peak_bytes, turn["memory_bytes"])
    print(f"{PROTOCOL} | compact | stream | 90 days | seeds 0-23 | {len(BRANCHES)} branches")
    print(f"{passed}/{episodes} episodes passed")
    print(f"Retained JSON memory per call: mean {total_bytes/calls:.2f} bytes, "
          f"peak {peak_bytes} bytes ({calls} calls)")


if __name__ == "__main__":
    main()
