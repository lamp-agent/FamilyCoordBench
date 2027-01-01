"""Collect evidence from actual vocabulary-check output, in any model order."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from familycoordbench.analysis import token_receipts as tokens
from familycoordbench.records import json_bytes


def example(alias, study):
    return {"sealed": True, "complete": True, "checkpoint": alias, "study": study}


def panel():
    rows = []
    for alias in reversed(tokens.MODELS):
        names = (
            tokens.replicates.STUDIES
            if alias in tokens.ACTORS
            else tokens.replicates.DEFAULT
        )
        rows.append(
            {"model": alias, "studies": {key: example(alias, key) for key in names}}
        )
    return rows


def write(path, rows):
    payload = "\r\n".join(json.dumps(row) for row in rows) + "\r\n"
    path.write_bytes(payload.encode("utf-8-sig"))


def verified(folder, name):
    models = tokens.MODELS if name in tokens.replicates.DEFAULT else tokens.ACTORS
    return (
        json.dumps({"models": models}),
        {},
        "manifest",
        {k: {"cost": {}} for k in models},
    )


def inputs(root, study, alias, expected, cost):
    return {}, example(alias, study), ("Windows", "3.12.10", 6, "0.3.19")


class TokenReceipts(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "vocabulary.jsonl"
        self.out = self.root / "windows-tokens.json"
        for obj, name, fn in (
            (tokens.replicates, "_verified", verified),
            (tokens.portability, "_archive_inputs", inputs),
        ):
            mock = patch.object(obj, name, side_effect=fn)
            self.addCleanup(mock.stop)
            mock.start()

    def test_collects_actual_json_lines_and_checks_each_study(self):
        rows = panel()
        write(self.src, rows)
        data = tokens.collect(self.root, self.src)
        self.assertEqual(data, {r["model"]: r["studies"] for r in rows})
        self.assertEqual(sum(map(len, data.values())), 32)
        with patch("sys.stdout"), patch("sys.stderr"):
            args = [str(self.root), str(self.src)]
            tokens.main([*args, "--out", str(self.out)])
            self.assertEqual(self.out.read_bytes(), json_bytes(data))
            tokens.main([*args, "--verify", str(self.out)])
            with self.assertRaises(SystemExit):
                tokens.main([*args, "--out", str(self.out)])
            self.out.write_bytes(b"stale")
            with self.assertRaises(SystemExit):
                tokens.main([*args, "--verify", str(self.out)])

    def test_rejects_missing_models_repeated_studies_and_unsealed_outputs(self):
        for mutate in (
            lambda r: r.pop(),
            lambda r: r.append(r[0]),
            lambda r: r[0].update(model="other"),
            lambda r: r[0]["studies"].pop("instructions"),
            lambda r: r[0]["studies"]["instructions"].update(sealed=False),
            lambda r: r[0]["studies"]["intentions"].update(complete=1),
            lambda r: r[0]["studies"]["instructions"].update(checkpoint=r[1]["model"]),
            lambda r: r[0]["studies"]["intentions"].update(token_total=0),
        ):
            rows = panel()
            mutate(rows)
            write(self.src, rows)
            with self.assertRaises(ValueError):
                tokens.collect(self.root, self.src)
        self.src.write_bytes(b'{"model":"a","studies":{"a":1,"a":2}}\n')
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            tokens.collect(self.root, self.src)

    def test_cannot_merge_different_runs_into_one_panel(self):
        write(self.src, panel())

        def mixed(root, study, alias, manifest, cost):
            env = (
                "Linux" if study == "intentions" else "Windows",
                "3.12.10",
                6,
                "0.3.19",
            )
            return {}, example(alias, study), env

        with (
            patch.object(tokens.portability, "_archive_inputs", side_effect=mixed),
            self.assertRaisesRegex(ValueError, "single recorded"),
        ):
            tokens.collect(self.root, self.src)
