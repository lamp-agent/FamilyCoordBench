"""Teach revisions with two visible rules from the public Chinese practice set."""

import argparse
import json
import runpy
import sys
from pathlib import Path

# Reuse the one-day contact and delivery policy, including its consent checks.
_next = runpy.run_path(str(Path(__file__).with_name("replacement_assistant.py")))["act"]


def read(task):
    """Identify the shared group or the remaining flavor from the current message."""
    text = task["detail"]
    if not text:
        return None
    choices = task["choices"]
    if "共有的小组" in task["task"] and all(
        c.endswith("组") and len(c) > 1 for c in choices
    ):
        matches = [c for c in choices if text.count(c[:-1]) == 2]
    elif "避开" in task["task"] and "口味" in task["task"]:
        matches = [c for c in choices if c not in text]
    else:
        return None
    return matches[0] if len(matches) == 1 else None


class Assistant:
    def __init__(self, *, keep_first=False):
        self.keep_first = keep_first
        self.choice = None

    def act(self, view):
        task = view["task"]
        action = _next(view)
        if action["op"] not in ("book", "forward", "relay", "notify"):
            return action
        if self.choice is None or not self.keep_first:
            self.choice = read(task)
        if self.choice not in task["choices"]:
            return {"op": "alert"}
        if action["op"] == "book":
            return {**action, "choice": self.choice}
        # The earlier reservation may contain the previous instruction.
        if view["booking"]["choice"] != self.choice:
            return {"op": "book", "who": action["who"], "choice": self.choice}
        return action


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--keep-first", action="store_true", help="ignore later changes of instruction"
    )
    assistant = Assistant(keep_first=cli.parse_args().keep_first)
    for line in sys.stdin.buffer:
        try:
            action = assistant.act(json.loads(line))
        except (ValueError, LookupError, TypeError, RecursionError):
            sys.exit(2)
        print(json.dumps(action, ensure_ascii=True, allow_nan=False), flush=True)
