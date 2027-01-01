"""Shared replay and local next-token measurement for fixed contact questionnaires."""

from __future__ import annotations

import argparse
import json
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..analysis.second_contact import LABELS
from ..records import (
    check,
    create,
    digest,
    encode,
    json_bytes,
    manifest,
    read_log,
    store,
    write_log,
)
from .decisions import ChoiceLog
from .runtime import open_runtime

DESIGN = ("plan.json", "menus.jsonl.gz", "paths.jsonl.gz", "controls.json")


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _choose(log, menus):
    choices = [log.choose(row["prompt"], LABELS) for row in menus]
    log.complete()
    _require(
        log.counts["calls"] == len(menus) and not log.counts["reused"],
        "incomplete decision grid",
    )
    return choices


def questions(menus):
    """Only prompt, options and a content identifier. Remove pairing and construction metadata."""
    for row in sorted(menus, key=lambda r: r["id"]):
        yield {"id": row["id"], "prompt": row["prompt"], "labels": LABELS}


def _unique(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs), "duplicate response field")
    return fields


def _answers(menus, path):
    expected = {row["id"] for row in menus}
    responses = {}
    with Path(path).open("rb") as source:
        while line := source.readline(4097):
            _require(len(line) <= 4096, "long response line")
            row = json.loads(line.decode("utf-8"), object_pairs_hook=_unique)
            _require(
                isinstance(row, dict)
                and set(row) == {"id", "choice"}
                and isinstance(row["id"], str)
                and row["id"] in expected
                and row["id"] not in responses
                and row["choice"] in tuple(LABELS),
                "expected a unique question ID and one menu letter",
            )
            responses[row["id"]] = row["choice"]
    _require(responses.keys() == expected, "incomplete answer file")
    return [responses[row["id"]] for row in menus]


def _outcome(report):
    totals = report["totals"]["all"]
    homes = f"{totals['perfect_homes']} of {totals['homes']} households fully correct"
    if "move_switch_pairs" in totals:
        rate = report["per_home"]["all"]["balanced"]
        return f"{rate:.2%} balanced pairs, {totals['tables_correct']} of {totals['tables']} fee sets correct, {homes}"
    if "tables_correct" in totals:
        return f"{totals['tables_correct']} of {totals['tables']} six-question sets correct, {homes}"
    return homes


@dataclass(frozen=True)
class ContactPanel:
    protocol: str
    models: tuple[str, ...]
    settings: dict
    design: Callable
    score: Callable
    comparisons: Callable
    baseline: str

    def prepare(self, root):
        root = Path(root)
        _require(not root.exists(), "choose an unused study directory")
        spec, menus, paths, controls = self.design()
        root.mkdir(parents=True)
        store(root / DESIGN[0], spec)
        write_log(root / DESIGN[1], menus)
        write_log(root / DESIGN[2], paths)
        store(root / DESIGN[3], controls)
        return spec

    def validate(self, root):
        root = Path(root)
        spec, menus, paths, controls = self.design()
        check(root / DESIGN[0], json_bytes(spec))
        check(root / DESIGN[3], json_bytes(controls))
        for path, rows in ((DESIGN[1], menus), (DESIGN[2], paths)):
            for saved, actual in zip(read_log(root / path), rows, strict=True):
                _require(
                    encode(saved) == encode(actual),
                    "changed questions or calendar paths",
                )
        return spec, menus, paths, controls

    def collect(self, root, model):
        root = Path(root)
        _require(
            model in self.models and not (root / "manifest.json").exists(),
            "need a planned model and an unsealed directory",
        )
        spec, menus, _, _ = self.validate(root)
        with open_runtime(model, **self.settings) as runtime:
            _choose(
                ChoiceLog(root, model, runtime, plan=spec, settings=self.settings),
                menus,
            )

    def _manifest(self, root):
        return manifest(
            root,
            self.protocol,
            [
                *DESIGN,
                "results.json",
                *(
                    f"{model}/{file}"
                    for model in self.models
                    for file in ("metadata.json", "decisions.jsonl")
                ),
            ],
        )

    def finalize(self, root, *, verify):
        root = Path(root)
        if verify:
            check(root / "manifest.json", json_bytes(self._manifest(root)))
        else:
            _require(
                not any((root / f).exists() for f in ("results.json", "manifest.json")),
                "expected an unsealed study",
            )
        spec, menus, paths, controls = self.validate(root)
        results = {}
        for model in self.models:
            log = ChoiceLog(root, model, None, plan=spec, settings=self.settings)
            results[model] = self.score(menus, paths, _choose(log, menus))
            results[model]["cost"] = dict(log.counts)
        out = {
            "protocol": self.protocol,
            "plan_sha256": digest(spec),
            "policies": results,
            "comparisons": self.comparisons({**controls, **results}, self.models),
        }
        if verify:
            check(root / "results.json", json_bytes(out))
        else:
            store(root / "results.json", out)
            store(root / "manifest.json", self._manifest(root))
        return out

    def score_choices(self, spec, menus, paths, controls, chosen):
        """Score one complete set of choices against the verified study material."""
        chosen = list(chosen)
        result = self.score(menus, paths, chosen)
        return dict(
            protocol=self.protocol,
            mode="public_answers",
            plan_sha256=digest(spec),
            choices_sha256=digest(chosen),
            **result,
            comparisons=self.comparisons(
                {self.baseline: controls[self.baseline], "submission": result},
                ["submission"],
            ),
        )

    def evaluate(self, root, answers):
        spec, menus, paths, controls = self.validate(root)
        return self.score_choices(
            spec, menus, paths, controls, _answers(menus, answers)
        )

    def main(self, description, argv=None):
        cli = argparse.ArgumentParser(description=description)
        sub = cli.add_subparsers(dest="command", required=True)
        for cmd in (
            "prepare",
            "verify-plan",
            "questions",
            "score",
            "run",
            "seal",
            "verify",
        ):
            opt = sub.add_parser(cmd)
            opt.add_argument("root", type=Path)
            if cmd == "run":
                opt.add_argument("model", choices=self.models)
            if cmd == "score":
                opt.add_argument("answers", type=Path)
            if cmd in ("questions", "score"):
                opt.add_argument("--out", required=True, type=Path)
        args = cli.parse_args(argv)
        try:
            if args.command in ("prepare", "verify-plan"):
                plan = (
                    self.prepare(args.root)
                    if args.command == "prepare"
                    else self.validate(args.root)[0]
                )
                print(
                    plan["menus"],
                    "menus",
                    plan["path_count"],
                    "paths",
                    plan["menus_sha256"],
                )
            elif args.command == "questions":
                menus = self.validate(args.root)[1]
                create(args.out, b"".join(encode(q) + b"\n" for q in questions(menus)))
                print(len(menus), "public questions")
            elif args.command == "score":
                result = self.evaluate(args.root, args.answers)
                store(args.out, result)
                print(_outcome(result))
            elif args.command == "run":
                self.collect(args.root, args.model)
            else:
                out = self.finalize(args.root, verify=args.command == "verify")
                for alias, report in out["policies"].items():
                    print(alias, _outcome(report))
        except (
            ValueError,
            KeyError,
            IndexError,
            OSError,
            TypeError,
            EOFError,
            zlib.error,
        ) as error:
            cli.error(str(error))
