"""One synthetic demonstration round. Never read a participant directory."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from study import distribution as d, review_round as rr
from tests.test_distribution import _DOM, page_form, save


def _answer(form, disagree=False):
    votes = []
    for card in form["cards"]:
        vote = dict(code=card["code"], actions=[])
        if "instructions" not in form:
            if "reading" in form["options"]:
                vote.update(reading="confirm", realism="natural")
            else:
                vote.update(realism=d.world.OPTIONS["realism"][0], burden=d.world.OPTIONS["burden"][0])
        votes.append(vote)
    if disagree:
        if "reading" in votes[0]:
            votes[0]["reading"] = "stop"
        else:
            votes[0]["actions"] = form["cards"][0]["choices"][:1]
        votes[1]["actions"] = None
        votes[2]["actions"] = "unknown"
    return dict(form=form, consent=True, votes=votes)


class ReviewRoundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        root = Path(work.name)
        cls.source, cls.delivery, cls.inbox, cls.first = (
            root / name for name in ("sources", "delivery", "inbox", "first"))
        cls.inbox.mkdir()
        cls.digest = d.prepare(cls.source, out=cls.delivery)["digest"]
        cls.forms = []
        for row in d.timing._load(cls.delivery / "admin" / "manifest.json")["entries"]:
            with ZipFile(cls.delivery / row["envelope"]) as packet:
                form = page_form(packet.read("review.html").decode("utf-8"))
            cls.forms.append(form)
            save(cls.inbox / f"{form['code']}.json", _answer(form, row["role"] == "B"))
        cls.args = (cls.source, cls.delivery, cls.inbox)
        cls.summary = rr.score(*cls.args, cls.first, expected_digest=cls.digest)
        info = d.timing._load(cls.first / "admin" / "dispatch.json")
        cls.judges = {entry["group"]: cls.first / "judges" / code / "J.html" for code, entry in info.items()}

    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.final = self.folder / "final"
        self.replies = self.folder / "arbitration"
        self.replies.mkdir()

    def test_no_raw_contents_and_distinct_denominators(self):
        report = self.summary
        self.assertEqual(report, d.timing._load(self.first / "report.json"))
        self.assertEqual(report["status"], "demonstration_only")
        self.assertFalse(report["verified_human_participation"])
        self.assertEqual((report["primary_forms"], report["primary_pairs"]), (12, 6))
        self.assertEqual(report["judge_forms"], {"required": 6, "returned": 0, "awaiting": 6})
        timing, members, world = [report["studies"][key] for key in ("timing", "members", "world")]
        self.assertEqual((timing["scenarios"], timing["pairs"]), (10, 5))
        self.assertEqual((members["messages"], members["slots"]), (64, 72))
        self.assertEqual((world["cards"], world["proposals"], world["simulated_paths"]), (7, 28, 32))
        self.assertEqual(members["comparison"]["initial"]["slots"]["total"], 72)
        self.assertNotIn("initial_kappa", members["fields"]["reading"])
        self.assertEqual(world["comparison"]["initial"]["cards_with_action_judgment"], 4)
        for record, missing, disputes in ((timing, 2, 1), (members, 8, 4), (world, 2, 1)):
            self.assertEqual(record["items_missing_any_field"], missing)
            self.assertEqual(record["items_unresolved"], disputes)
            self.assertEqual(record["items_awaiting_adjudication"], disputes)
            self.assertGreaterEqual(record["review_needed"], disputes)
            self.assertEqual(record["fields"]["actions"]["missing"], missing)
        text = d.compact(report)
        for raw in (self.digest, str(self.source), '"batch"', '"code"', "qwen", *d.GROUPS):
            self.assertNotIn(raw, text)
        for form in self.forms:
            self.assertNotIn(form["code"], text)
            for card in form["cards"]:
                self.assertNotIn(card["text"], text)
                self.assertNotIn(card["code"], text)

    def test_recorded_judge_order_controls_replay_and_mixing_is_rejected(self):
        def manifest(folder):
            return d.timing._load(folder / "admin/manifest.json")

        base = dict(expected_digest=self.digest)
        legacy = self.folder / "original"
        report = rr.score(*self.args, legacy, **base, original_member_order=True)
        self.assertEqual(report, self.summary)
        self.assertNotIn("member_judge_order", manifest(legacy))
        self.assertEqual(manifest(self.first)["member_judge_order"], d.members.JUDGE_ORDER)
        self.assertEqual(rr.verify(*self.args, legacy, **base), report)
        dispatch = d.timing._load(legacy / "admin/dispatch.json")
        for code, row in dispatch.items():
            group = row["group"]
            path = legacy / "judges" / code / "J.html"
            if not group.startswith("members-"):
                self.assertEqual(path.read_bytes(), self.judges[group].read_bytes())
                continue
            self.assertNotEqual(self.judges[group].parent.name, code)
            save(self.replies / (code + ".json"), _answer(page_form(path.read_text("utf-8"))))
        with self.assertRaisesRegex(ValueError, "unnecessary adjudication"):
            rr.score(*self.args, self.final, **base, judges=self.replies)
        self.assertFalse(self.final.exists())
        with redirect_stdout(StringIO()):
            rr.main(["score", *map(str, self.args), str(self.final), "--digest", self.digest,
                     "--judges", str(self.replies), "--original-member-order"])
        verified = rr.verify(*self.args, self.final, **base, judges=self.replies)
        self.assertEqual(verified["judge_forms"]["returned"], 4)
        self.assertEqual(verified["studies"]["members"]["comparison"]["initial"],
                         self.summary["studies"]["members"]["comparison"]["initial"])

    def test_unrecognized_or_removed_order_is_not_a_valid_round(self):
        shutil.copytree(self.first, self.final)
        path = self.final / "admin/manifest.json"
        record = d.timing._load(path)
        save(path, dict(record, member_judge_order="next"))
        with self.assertRaisesRegex(ValueError, "unknown member judge order"):
            rr.verify(*self.args, self.final, expected_digest=self.digest)
        del record["member_judge_order"]
        path.write_bytes(rr.json_bytes(record))
        with self.assertRaises(ValueError):
            rr.verify(*self.args, self.final, expected_digest=self.digest)

    def test_selective_judgments_and_read_only_verification(self):
        selected = ("timing-01", "members-02", "world-01")
        for name, path in self.judges.items():
            html = path.read_text(encoding="utf-8")
            form = page_form(html)
            self.assertEqual(path.parent.name, form["code"])
            self.assertEqual(len(form["cards"]), 1)
            self.assertFalse({"role", "group", "version"} & set(form))
            for leak in ("form.role", "原始意见", "应再问本人", "可以定给", "qwen", "http:"):
                self.assertNotIn(leak, html)
            if name in selected:
                data = _answer(form)
                if name == "members-02":
                    data["votes"][0]["reading"] = "ask"  # A third answer leaves the conflict open.
                save(self.replies / f"reply-{name}.json", data)
        options = dict(expected_digest=self.digest, judges=self.replies)
        final = rr.score(*self.args, self.final, **options)
        self.assertEqual(final["judge_forms"], {"required": 6, "returned": 3, "awaiting": 3})
        self.assertEqual(len(list((self.final / "judges").glob("*/J.html"))), 3)
        for key in rr.STUDIES:
            prior = self.summary["studies"][key]
            current = final["studies"][key]
            for field in prior["fields"]:
                self.assertEqual(prior["fields"][field]["initial_agreement"],
                                 current["fields"][field]["initial_agreement"])
            if key == "members":
                self.assertEqual((current["items_unresolved"], current["items_awaiting_adjudication"]), (4, 3))
            else:
                self.assertEqual(current["fields"]["actions"]["decisions"]["adjudicated"], 1)
                self.assertEqual(current["items_unresolved"], 0)
        self.assertEqual(final["studies"]["world"]["comparison"]["current"]["cards_with_action_judgment"], 5)
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.final.rglob("*") if p.is_file()}
        receipt = sha256((self.final / "admin" / "manifest.json").read_bytes()).hexdigest()
        self.assertEqual(rr.verify(*self.args, self.final, expected_round_digest=receipt, **options), final)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in self.final.rglob("*") if p.is_file()})

    @unittest.skipUnless(shutil.which("node"), "optional offline JavaScript smoke test requires Node")
    def test_real_judge_scripts_match_all_six_scorers(self):
        scripts = [p.read_text(encoding="utf-8").split("<script>", 1)[1].split("</script>", 1)[0]
                   for p in self.judges.values()]
        process = subprocess.run([shutil.which("node"), "-e", _DOM], input=d.compact(scripts).encode(),
                                 capture_output=True, timeout=20, check=True)
        for vote in json.loads(process.stdout):
            save(self.replies / (vote["form"]["code"] + ".json"), vote)
        result = rr.score(*self.args, self.final, expected_digest=self.digest, judges=self.replies)
        self.assertEqual(result["judge_forms"], {"required": 6, "returned": 6, "awaiting": 0})
        self.assertFalse((self.final / "judges").exists())

    def test_no_incomplete_primary_round_or_partial_outputs(self):
        other = self.folder / "short"
        shutil.copytree(self.inbox, other)
        next(other.iterdir()).unlink()
        with self.assertRaisesRegex(ValueError, "twelve"):
            rr.score(self.source, self.delivery, other, self.final, expected_digest=self.digest)
        self.assertFalse(self.final.exists())
        with self.assertRaises(ValueError):
            rr.score(*self.args, self.final, expected_digest="f" * 64)
        self.assertFalse(self.final.exists())
        self.assertEqual(list(self.folder.glob(".review-*")), [])
        with self.assertRaises(ValueError):
            rr.score(*self.args, self.first, expected_digest=self.digest)

    def test_wrong_judge_form_and_redacted_diagnostics(self):
        path = self.replies / "do-not-report-a-name.json"
        data = _answer(page_form(self.judges["world-01"].read_text(encoding="utf-8")))
        data["form"]["cards"][0]["text"] = "private text"
        save(path, data)
        stream = StringIO()
        with redirect_stderr(stream), redirect_stdout(stream), self.assertRaises(SystemExit):
            rr.main(["score", *map(str, self.args), str(self.final), "--digest", self.digest,
                     "--judges", str(self.replies)])
        self.assertNotIn(str(self.replies), stream.getvalue())
        self.assertNotIn(path.name, stream.getvalue())
        self.assertNotIn("private text", stream.getvalue())
        self.assertFalse(self.final.exists())
        self.assertEqual(list(self.folder.glob(".review-*")), [])
        save(self.replies / "copy.json", data)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            rr.score(*self.args, self.final, expected_digest=self.digest, judges=self.replies)
        self.assertFalse(self.final.exists())

    def test_verify_reconstructs_private_records_and_rejects_modified_output(self):
        shutil.copytree(self.first, self.final)
        path = self.final / "admin" / "initial" / "world-01" / "items.jsonl"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaises(ValueError):
            rr.verify(*self.args, self.final, expected_digest=self.digest)
        with self.assertRaisesRegex(ValueError, "round digest"):
            rr.verify(*self.args, self.first, expected_digest=self.digest, expected_round_digest="f" * 64)

    def test_completed_downloads_can_all_be_skipped(self):
        blank = self.folder / "skips"
        blank.mkdir()
        for form in self.forms:
            answer = _answer(form)
            for vote in answer["votes"]:
                vote.update({k: None for k in vote if k != "code"})
            save(blank / (form["code"] + ".json"), answer)
        report = rr.score(self.source, self.delivery, blank, self.final, expected_digest=self.digest)
        self.assertEqual(report["status"], "empty")
        self.assertEqual(report["judge_forms"]["required"], 0)
        for item in report["studies"].values():
            self.assertIsNone(item["fields"]["actions"]["initial_agreement"])
            self.assertEqual(item["fields"]["actions"]["compared"], 0)
            self.assertEqual(item["items_unresolved"], 0)


if __name__ == "__main__":
    unittest.main()
