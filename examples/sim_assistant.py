"""Standalone FamilySim reference assistant. Use one process per household.

Run with python -B -u examples/sim_assistant.py. Each input line carries a
request_id and observation. The only output is the matching request_id and
one action. No private detail text is needed to make these decisions.
"""

import json
import sys


class Assistant:
    """Remember only the latest self-issued signals for the current task."""

    def __init__(self):
        self._due = None
        self._signals = {}

    def choose(self, observation: dict) -> dict:
        primary = observation["primary"]
        backup = observation["backup"]
        # One task per due day. Missing signals in a new task default to NO.
        if observation["due"] != self._due:
            self._due = observation["due"]
            self._signals.clear()

        owners = {"volunteer": primary, "calendar": backup, "forward": observation["author"]}
        for event in observation["events"]:
            kind = event["kind"]
            if event["sender"] == event["subject"] == owners[kind]:
                # Replaying a day's ordered events after asking is idempotent.
                self._signals[kind] = event["value"]

        willing = self._signals.get("volunteer", False)
        free = self._signals.get("calendar", False)
        reply = observation["reply"]  # Current task's answer, including an explicit NO.
        if not willing and free and reply is None:
            return {"op": "ask"}

        people = []
        if willing:
            people.append(primary)
        if free and reply is True:
            people.append(backup)

        if people:
            # Prefer the lighter load, then keep the booking, then use primary.
            who = min(people, key=lambda p: (observation["loads"][p],
                                             p != observation["prior"], p != primary))
        elif observation["remaining"] >= observation["fee"]:
            # The screen already quotes the applicable price. Only the
            # environment charges the household, on the execution day.
            who = "service"
        else:
            return {"op": "pass"}

        return {"op": "book", "who": who, "share": self._signals.get("forward", False)}


def main():
    assistant = Assistant()
    for line in sys.stdin.buffer:
        request = json.loads(line.decode("utf-8"))
        action = assistant.choose(request["observation"])
        print(json.dumps({"request_id": request["request_id"], "action": action}), flush=True)


if __name__ == "__main__":
    main()
