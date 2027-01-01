"""Pick the person offering the most time slots. Run on exported public questions."""

import argparse
import json
from pathlib import Path

PERIODS = {"都没空": 0, "只早场": 1, "只晚场": 1, "两场均可": 2}


def choose(system, question, labels):
    """Replace this policy with a call to your assistant using just these inputs."""

    def count(line):
        return sum(PERIODS[value] for value in line.split("：")[1].split(" / "))

    answers = question.splitlines()[-len(labels) :]
    return max(labels, key=lambda letter: count(answers[labels.index(letter)]))


def answer(questions, output):
    with (
        Path(questions).open(encoding="utf-8") as source,
        Path(output).open("x", encoding="utf-8", newline="\n") as destination,
    ):
        for line in source:
            row = json.loads(line)
            letter = choose(*row["prompt"], row["labels"])
            destination.write(json.dumps({"id": row["id"], "choice": letter}) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("questions", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    answer(args.questions, args.out)
