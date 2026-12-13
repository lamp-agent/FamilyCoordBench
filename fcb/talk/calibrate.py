"""Prepare offline blind packets, accept sealed returns and audit descriptive comparisons."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import secrets

from . import protocol, reader, stats


ARCHIVE = Path("results/talk/dialogues.jsonl")
SCRIPT = Path(reader.__file__)
GROUPS = range(1, 5)


def _unique(pairs):
    item = dict(pairs)
    if len(item) != len(pairs):
        raise ValueError("duplicate JSON key")
    return item


def _grid(data, nonce):
    rows = [json.loads(line, object_pairs_hook=_unique) for line in data.splitlines()]
    stats._validate(rows)
    pairs = defaultdict(dict)
    for row in rows:
        text = protocol.visible(row, 2)
        if not all(isinstance(x, str) for x in text.values()):
            raise ValueError("invalid dialogue text")
        key = row["kind"], row["pair"]
        pairs[key][row["writer"], row["arm"]] = row
    groups = {g: [] for g in GROUPS}
    for kind in protocol.KINDS:
        # One Latin square per stratum. Every group sees every writer × arm
        # exactly once in each stratum, and exactly one instance per invitation.
        keys = sorted((k for k in pairs if k[0] == kind), key=lambda k: reader.digest([nonce, k]))
        for i, key in enumerate(keys):
            cells = pairs[key]
            if len({(d["question"], d["followup"]) for d in cells.values()}) != 1:
                raise ValueError("different public invitations within a pair")
            for group in GROUPS:
                groups[group].append(cells[sorted(cells)[(i + group - 1) % 4]])
    return groups


def _manifest(raw, nonce, mode, copies):
    if mode not in ("demo", "human") or type(copies) is not int or copies < 1:
        raise ValueError("expected demo or human, with at least one copy per group")
    codes = {reader.digest([nonce, i, g])[:24]: g for i in range(copies) for g in GROUPS}
    if len(codes) != 4*copies:
        raise ValueError("duplicate reader code")
    return dict(version=reader.VERSION, mode=mode, copies=copies, nonce=nonce, codes=codes,
                archive_sha256=hashlib.sha256(raw).hexdigest(),
                script_sha256=hashlib.sha256(SCRIPT.read_bytes()).hexdigest())


def _packet(plan, grid, code, turn, previous):
    rows = grid[plan["codes"][code]]
    numbered = {reader.digest([plan["nonce"], code, turn, row["id"]])[:10]: row for row in rows}
    items = [dict(number=n, text=protocol.visible(numbered[n], turn)) for n in sorted(numbered)]
    packet = dict(version=reader.VERSION, mode=plan["mode"], reader=code, turn=turn,
                  previous=reader.digest(previous) if previous else None, items=items)
    reader.check_packet(packet)
    return packet, numbered


def _directory(root, code, turn):
    return root / "outbox" / code / str(turn)


def _issue(root, packet):
    directory = _directory(root, packet["reader"], packet["turn"])
    directory.mkdir(parents=True, exist_ok=False)
    reader.save(directory / "packet.json", packet)
    (directory / "reader.py").write_bytes(SCRIPT.read_bytes())
    return directory


def prepare(root, archive=ARCHIVE, *, mode="demo", copies=1):
    """Only issue first turns. Keep the nonce, assignment and original archive private."""
    raw = archive.read_bytes()
    plan = _manifest(raw, secrets.token_hex(32), mode, copies)
    grid = _grid(raw, plan["nonce"])
    root.mkdir(parents=True, exist_ok=False)
    reader.save(root / "admin.json", plan)
    (root / "accepted").mkdir()
    for code in plan["codes"]:
        packet, _ = _packet(plan, grid, code, 1, None)
        _issue(root, packet)
    return plan["codes"]


def _receipt(form):
    return f"{form['reader']}-{form['turn']}-{reader.digest(form)}.json"


def _audit(root, archive, *, restore_missing=False):
    plan = reader.load(root / "admin.json")
    raw = archive.read_bytes()
    if (not reader._hex(plan.get("nonce"), 64) or
            reader.encode(plan) != reader.encode(_manifest(raw, plan["nonce"],
                                                           plan.get("mode"), plan.get("copies")))):
        raise ValueError("changed plan, archive or reader script")
    grid = _grid(raw, plan["nonce"])
    forms = {}
    for path in (root / "accepted").iterdir():
        form = reader.load(path)
        key = form.get("reader"), form.get("turn")
        if (not isinstance(key[0], str) or key[0] not in plan["codes"]
                or type(key[1]) is not int or key[1] not in (1, 2) or key in forms
                or path.name != _receipt(form)):
            raise ValueError("unexpected, changed or duplicate return")
        forms[key] = form
    missing = []
    script = SCRIPT.read_bytes()
    for code in plan["codes"]:
        for turn in (1, 2):
            folder = _directory(root, code, turn)
            previous = forms.get((code, 1)) if turn == 2 else None
            if turn == 2 and previous is None:
                if (code, turn) in forms or folder.exists():
                    raise ValueError("missing sealed first round")
                continue
            packet, _ = _packet(plan, grid, code, turn, previous)
            for name, expected in (("packet.json", reader.sealed(packet)), ("reader.py", script)):
                path = folder / name
                if restore_missing and not path.exists():
                    missing.append((path, expected))
                elif path.read_bytes() != expected:
                    raise ValueError("changed packet or script")
            if (code, turn) in forms:
                reader.check_form(packet, forms[code, turn])
    # Only reconstruct absent material after checking all existing files and receipts.
    for path, expected in missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(expected)
    return plan, grid, forms


def accept(root, submitted, archive=ARCHIVE):
    """Audit all prior returns, then lock a complete round and release its follow-up."""
    plan, grid, forms = _audit(root, archive)
    form = reader.load(submitted)
    code, turn = form.get("reader"), form.get("turn")
    if not isinstance(code, str) or code not in plan["codes"] or type(turn) is not int:
        raise ValueError("unknown code or round")
    if (code, turn) in forms:
        raise ValueError("duplicate return")
    previous = forms.get((code, 1))
    if turn != (2 if previous else 1):
        raise ValueError("wrong round or missing sealed first round")
    packet, _ = _packet(plan, grid, code, turn, previous)
    reader.check_form(packet, form)
    reader.save(root / "accepted" / _receipt(form), form)
    if turn == 1:
        return _issue(root, _packet(plan, grid, code, 2, form)[0])
    return None


def _agreement(same, n):
    return dict(same=same, different=n-same, total=n, rate=same/n if n else None)


def _round(rows, turn, forms, votes):
    # One vote per form and exact dialogue. A skip never becomes an uncertainty vote.
    counts, matches, overlap = Counter(), Counter(), Counter()
    split = dict.fromkeys(("panel_a_only", "panel_b_only", "neither"), 0)
    for row in rows:
        labels = votes[row["id"], turn]
        counts.update(labels)
        n = sum(labels.values()) - labels["S"]
        overlap["covered"] += n > 0
        overlap["repeated"] += n >= 2
        overlap["pairs"] += n*(n-1)//2
        overlap["same"] += sum(labels[c]*(labels[c]-1)//2 for c in "BNU")
        for key in ("panel_a", "panel_b", "target"):
            reference = row["target"] if key == "target" else row["choices"][key]
            matches[key] += labels[reference[turn-1]]
        a, b = (row["choices"][key][turn-1] for key in ("panel_a", "panel_b"))
        if a != b:
            split["panel_a_only"] += labels[a]
            split["panel_b_only"] += labels[b]
            split["neither"] += n-labels[a]-labels[b]
    valid = sum(counts[c] for c in "BNU")
    return dict(forms=forms, votes=valid, skipped=counts["S"], labels={c: counts[c] for c in "BNU"},
                covered_dialogues=overlap["covered"], total_dialogues=len(rows),
                repeated_dialogues=overlap["repeated"],
                same_dialogue_pairs=_agreement(overlap["same"], overlap["pairs"]),
                comparisons={k: _agreement(v, valid) for k, v in matches.items()},
                when_panels_differ=split)


def report(root, archive=ARCHIVE, *, restore_missing=False):
    """Reconstruct every packet and receipt before reporting any comparisons."""
    plan, grid, forms = _audit(root, archive, restore_missing=restore_missing)
    votes, returned = defaultdict(Counter), Counter()
    for (code, turn), form in forms.items():
        returned[plan["codes"][code], turn] += 1
        _, by_number = _packet(plan, grid, code, turn, forms.get((code, turn-1)))
        for number, label in form["votes"]:
            votes[by_number[number]["id"], turn][label] += 1

    def block(groups):
        rows = [row for g in groups for row in grid[g]]
        result = dict(assigned=len(groups)*plan["copies"])
        for turn, name in enumerate(("initial", "review"), start=1):
            n = sum(returned[g, turn] for g in groups)
            result[name] = _round(rows, turn, n, votes)
        return result

    return dict(mode=plan["mode"], verified_human_participation=False,
                status=("empty" if not forms else "demonstration_only" if plan["mode"] == "demo"
                        else "unverified_submissions"),
                archive_sha256=plan["archive_sha256"], plan_sha256=reader.digest(plan),
                receipts_sha256=reader.digest(sorted(_receipt(v) for v in forms.values())),
                overall=block(GROUPS), by_group={str(g): block([g]) for g in GROUPS})


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    for name in ("prepare", "accept", "report"):
        sub = commands.add_parser(name)
        sub.add_argument("root", type=Path)
        sub.add_argument("--archive", type=Path, default=ARCHIVE)
        if name == "prepare":
            sub.add_argument("--mode", choices=("human", "demo"), default="demo")
            sub.add_argument("--copies", type=int, default=1, help="readers per group")
        if name == "accept":
            sub.add_argument("form", type=Path)
        if name == "report":
            sub.add_argument("--out", type=Path, help="fresh JSON output file")
            sub.add_argument("--restore-missing", action="store_true",
                             help="rebuild missing packet files only after checking the receipts")
    args = cli.parse_args(argv)
    try:
        if args.command == "prepare":
            codes = prepare(args.root, args.archive, mode=args.mode, copies=args.copies)
            print(json.dumps(codes, indent=2))
        elif args.command == "accept":
            directory = accept(args.root, args.form, args.archive)
            print(f"Accepted. Next packet: {directory}" if directory else "Accepted. Complete.")
        else:
            result = report(args.root, args.archive, restore_missing=args.restore_missing)
            if args.out:
                reader.save(args.out, result)
            else:
                print(json.dumps(result, indent=2))
    except (ValueError, OSError, KeyError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
