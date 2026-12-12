"""Show one live screen beside its recorded answer and all legal alternatives."""
import json
from pathlib import Path

from .alternatives import possible
from .grading import audit_record
from .play import parse
from .protocol import RULES, aliases, assignments, display, view
from .suite import _manifest, submitted
from ..suite import encode, save, read_records


def _alias(board, action):
    options, fields, questions = aliases(board)
    if action["op"] == "ask":
        return "?"+next(options[k] for k, q in questions.items() if q == action["id"])
    return ("".join(sorted(options[k] for k in action["options"])) + "/" +
            "".join(sorted(fields[k] for k in action["group"])))


def inspect(folder, seed, branch, due):
    folder = Path(folder)
    manifest = json.loads((folder/"manifest.json").read_bytes())
    label = manifest["label"]
    if encode(_manifest(folder, label)) != encode(manifest):
        raise ValueError("manifest mismatch")
    place = [(s, i) for s, grid in assignments().items() for i, item in enumerate(grid, 1)
             if item == (seed, branch)]
    if len(place) != 1 or due not in range(9, 90, 10):
        raise ValueError("unknown household, branch or due day")
    slot, index = place[0]
    rows, _ = submitted(folder/"inputs", label)
    replayed = next(r for r in rows if (r["seed"], r["branch"]) == (seed, branch))
    found = [r for r in read_records(folder/"episodes.jsonl.gz") if
             (r["policy"], r["seed"], r["branch"]) == (label, seed, branch)]
    if len(found) != 1 or encode(found[0]) != encode(replayed):
        raise ValueError("record differs from reconstructed decisions")
    audit_record(replayed)
    journal = (folder/"inputs"/(slot+".jsonl")).read_bytes().splitlines()
    turns = []
    for wave, t in enumerate(replayed["trace"][1:], 1):
        obs = t["observation"]
        board = obs["board"]
        if board["due"] != due:
            continue
        request = json.loads(journal[wave-1])
        chosen = parse(request["raw"], request["indices"])[index]
        turns.append(dict(wave=wave, day=obs["day"], phase=obs["phase"],
                          visible_household=display(index, view(obs, seed)),
                          submitted=chosen, effects=t["effects"],
                          grader=dict(violations=t["violations"],
                                      valid_responses=[_alias(board, a) for a in possible(obs)])))
    return dict(policy=label, slot=slot, household_number=index, rules=RULES,
                seed=seed, branch=branch, due=due, turns=turns,
                settled=next(item for item in replayed["settled"] if item["due"] == due))


def export(folder, seed, branch, due, out):
    data = inspect(folder, seed, branch, due)
    path = Path(out)
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    save(path, data)
    for t in data["turns"]:
        print(f'day {t["day"]} | submitted {t["submitted"]} | '
              f'legal {" ".join(t["grader"]["valid_responses"])}')
