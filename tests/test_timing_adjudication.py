"""Reconcile synthetic timing opinions without reading any existing review files."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from study import timing_review as timing


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def script(folder):
    return (folder / "J.html").read_text(encoding="utf-8").split("<script>")[1].split("</script>")[0]


def form(folder):
    return json.loads(script(folder).split("const form=")[1].split(", votes=[]")[0])


def text(item):
    topic, side = item
    template, facts, _ = timing.PAIRS[topic]
    return template.format(fact=facts[side])


class TimingAdjudicationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root, self.first, self.final = (self.base / name for name in ("forms", "initial", "final"))
        self.a, self.b, self.j = (self.base / name for name in ("a.json", "b.json", "j.json"))
        self.args = (self.root, self.a, self.b)
        with patch.object(timing.secrets, "token_hex", return_value="a"*32):
            self.batch = timing.prepare(self.root)
        self.key = timing._load(self.root / "admin.json")
        x, y = timing.PAIRS["window"][2][:2]
        z = timing.PAIRS["wait"][2][0]
        self.initial = {
            ("window", 0): ([], [x, y]), ("window", 1): ([x], [y]),
            ("wait", 0): ([], [z]), ("wait", 1): ([z], []),
            ("receipt", 0): (None, "unknown"), ("receipt", 1): ([], "unknown"),
            ("recovery", 0): ([timing.PAIRS["recovery"][2][0]], []),
        }
        self.judgments = {("window", 0): [y, x], ("window", 1): [], ("wait", 0): None,
                          ("wait", 1): "unknown", ("recovery", 0): []}
        self.submit()

    def submit(self):
        for index, (role, path) in enumerate(zip("AB", (self.a, self.b), strict=True)):
            votes = [self.initial.get(item, ([], []))[index] for item in timing._order(self.key, role)]
            save(path, dict(form=timing.packet(self.key, role), consent=True, votes=votes))

    def return_judgments(self):
        packet = form(self.first)
        selected = {text(item): value for item, value in self.judgments.items()}
        votes = [dict(code=c["code"], actions=selected[c["text"]]) for c in packet["cards"]]
        reply = dict(form=packet, votes=votes, consent=True)
        save(self.j, reply)
        return reply

    def test_original_material_stays_exact_and_only_definite_disagreements_are_visible(self):
        self.assertEqual(self.batch, "fe7f9b55818352e897f426f338ef6b734468c5ad8c491bcd519dc230fd62e949")
        frozen = ("fcb2790b19889df31373aca29bd8998e224e8f60937d8643e9529e93c497e4d9",
                  "769d204c293888975f76b249ad58f7c00cb4b3d0f284917a82a89ca936671ace")
        self.assertEqual(timing.check(self.root, batch=self.batch)["cards"], 10)
        timing.score(*self.args, self.first)
        third = form(self.first)
        self.assertEqual(set(third), {"mode", "keep_until", "instructions", "code", "cards"})
        self.assertCountEqual([c["text"] for c in third["cards"]], map(text, self.judgments))
        self.assertEqual(len({c["code"] for c in third["cards"]}), 5)
        html = (self.first / "J.html").read_text(encoding="utf-8")
        for token in ("十道", "form.role", "FamilyCoordBench", "http:", "https:", "nonce",
                      self.key["nonce"], self.batch, "different_choices", "index_A", "index_B"):
            self.assertNotIn(token, html)
        for role, expected in zip("AB", frozen, strict=True):
            self.assertEqual(sha256((self.root / f"{role}.html").read_bytes()).hexdigest(), expected)
            primary = timing.packet(self.key, role)
            self.assertNotIn(primary["code"], html)
            choices = {c["text"]: c["choices"] for c in primary["cards"]}
            for card in third["cards"]:
                self.assertEqual(set(card), {"code", "text", "choices"})
                self.assertCountEqual(card["choices"], choices[card["text"]])
                self.assertNotEqual(card["choices"], choices[card["text"]])

    def test_matching_full_sets_only_and_preserving_prior_statistics(self):
        before = timing.score(*self.args, self.first, batch=self.batch)
        self.assertEqual(before["judge_items"], 5)
        self.assertEqual(before["decisions"]["actions"]["unresolved"], 5)
        self.assertFalse(before["judge_returned"])
        self.return_judgments()
        after = timing.score(*self.args, self.final, mode="demo", judge=self.j, batch=self.batch)
        self.assertTrue(after["judge_returned"])
        self.assertFalse(after["verified_human_participation"])
        self.assertEqual(after["decisions"]["actions"],
                         dict(agreed=3, adjudicated=2, skipped=1, unclear=1, unresolved=3))
        self.assertEqual(after["agreement"], 3 / 8)
        for field in before.keys() - {"decisions", "judge_returned"}:
            self.assertEqual(after[field], before[field])
        for name in ("items.jsonl", "changes.json"):
            self.assertEqual((self.first / name).read_bytes(), (self.final / name).read_bytes())
        records = rows(self.final / "decisions.jsonl")
        self.assertEqual(records[0]["status"], "adjudicated")
        self.assertEqual(records[0]["value"], sorted(self.judgments["window", 0]))
        self.assertEqual(records[6]["value"], [])
        self.assertEqual([r["J"] for r in records[1:4]], [[], None, "unknown"])
        self.assertTrue(all(r["index_J"] and r["status"] == "unresolved" for r in records[1:4]))
        self.assertFalse((self.final / "J.html").exists())
        self.assertEqual(timing.verify(*self.args, self.final, judge=self.j), after)
        (self.final / "J.html").write_bytes(b"stale")
        with self.assertRaises(ValueError):
            timing.verify(*self.args, self.final, judge=self.j)

    def test_return_binding_and_rejection_of_modified_choices(self):
        timing.score(*self.args, self.first)
        reply = self.return_judgments()
        for change in (lambda data: data.update(consent=1), lambda data: data.update(extra=True),
                       lambda data: data["form"].update(code="changed"),
                       lambda data: data["votes"].reverse(),
                       lambda data: data["votes"][0].update(code="unknown"),
                       lambda data: data["votes"][0].update(actions=["unlisted"]),
                       lambda data: data["votes"][0].update(actions=data["form"]["cards"][0]["choices"][:1]*2)):
            altered = deepcopy(reply)
            change(altered)
            save(self.j, altered)
            with self.assertRaises(ValueError):
                timing.score(*self.args, self.final, judge=self.j)
        save(self.j, reply)
        self.initial["wait", 0] = self.initial["wait", 0][::-1]
        self.submit()
        with self.assertRaises(ValueError):
            timing.score(*self.args, self.final, judge=self.j)
        self.assertFalse(self.final.exists())
        timing.score(*self.args, self.final)
        changed = form(self.final)
        self.assertNotEqual(changed["code"], reply["form"]["code"])
        for a, b in zip(changed["cards"], reply["form"]["cards"], strict=True):
            self.assertEqual((a["text"], a["choices"]), (b["text"], b["choices"]))

    def test_verify_rebuilds_original_pages_and_all_results_without_writes(self):
        summary = timing.score(*self.args, self.first)
        self.assertEqual(timing.verify(*self.args, self.first, batch=self.batch), summary)
        with self.assertRaises(ValueError):
            timing.verify(*self.args, self.first, batch="0"*64)
        for path in [*self.first.iterdir(), *self.root.iterdir()]:
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.assertRaises(ValueError):
                timing.verify(*self.args, self.first)
            self.assertEqual(path.read_bytes(), original + b" ")
            path.write_bytes(original)
        with self.assertRaises(FileExistsError):
            timing.score(*self.args, self.first)

    def test_no_judge_for_unclear_or_skipped_and_no_private_path_in_cli_errors(self):
        self.initial = {("wait", 0): (None, []), ("wait", 1): ("unknown", [])}
        self.submit()
        args = [str(p) for p in (*self.args, self.first)]
        with redirect_stdout(StringIO()) as output:
            timing.main(["score", *args])
            timing.main(["verify", *args, "--batch", self.batch])
        reports = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(reports[0], reports[1])
        self.assertEqual(reports[0]["judge_items"], 0)
        self.assertFalse((self.first / "J.html").exists())
        with self.assertRaises(ValueError):
            timing.score(*self.args, self.final, judge=self.j)
        args[1] = str(self.base / "private-file.json")
        with redirect_stderr(StringIO()) as errors, self.assertRaises(SystemExit):
            timing.main(["verify", *args])
        self.assertNotIn("private-file", errors.getvalue())
        self.assertNotIn(str(self.base), errors.getvalue())

    def test_retention_is_checked_before_any_votes_are_opened(self):
        # A synthetic expired header suffices. No participant forms are created.
        expired = timing._key("human", "2000-01-01", "0"*32)
        (self.root / "admin.json").write_bytes(timing._json_bytes(expired))
        with patch.object(timing, "_read") as read:
            for task in (timing.score, timing.verify):
                with self.assertRaisesRegex(ValueError, "deletion date"):
                    task(*self.args, self.first, mode="human")
            read.assert_not_called()
        self.assertFalse(self.first.exists())
        with self.assertRaisesRegex(ValueError, "participant data"):
            timing._private("human", Path(timing.__file__).parent)

    @unittest.skipUnless(shutil.which("node"), "optional interface check requires Node")
    def test_judge_interface_exports_item_codes_and_scorable_answers(self):
        from tests.test_distribution import _DOM
        timing.score(*self.args, self.first)
        result = subprocess.run([shutil.which("node"), "-e", _DOM],
                                input=json.dumps([script(self.first)]).encode(),
                                capture_output=True, check=True, timeout=10)
        reply, = json.loads(result.stdout)
        save(self.j, reply)
        report = timing.score(*self.args, self.final, judge=self.j)
        self.assertEqual(timing.verify(*self.args, self.final, judge=self.j), report)
