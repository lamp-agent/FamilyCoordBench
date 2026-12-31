"""Exercise the live recovery menu and offline audit without any model weights."""
from __future__ import annotations

from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from familycoordbench.experiments import recovery as study, runtime
from familycoordbench.records import digest, encode, json_bytes, manifest, read_log, write_log
from familycoordbench.world.traces import replay


SEED = 1031


def play(letters, fault="before", order="original"):
    prompts = []

    def choose(prompt):
        prompts.append(prompt)
        return letters[len(prompts) - 1]

    item = study._record((SEED, order, fault), "mock", choose)
    return item, prompts


class RecoveryPolicy(unittest.TestCase):
    def test_callback_must_choose_one_letter(self):
        for invalid in ("", "AB", "X", None, 1):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                play([invalid])

    def test_require_a_lost_booking_and_valid_menu(self):
        for left in (0, study.BUDGET + 1):
            with self.assertRaises(ValueError):
                study.messages({}, {}, "original", left)
        with self.assertRaises(ValueError):
            study.options("missing", {"who": "m0"})
        worker = study.Recovery("original", "repair")
        with self.assertRaises(ValueError):
            worker.act(dict(pending="errand-1", last={"action": {"op": "query"}}))

    def test_menu_and_every_reachable_receipt(self):
        seen = set()
        for fault, letters, expected in (
            ("before", "ABCDF", "unknown queried booked queued notified"),
            ("after", "ABDEF", "unknown queried unchanged notified alerted"),
            ("before", "DADCF", "unknown query_required queried booking_required queued"),
        ):
            item, prompts = play(letters, fault)
            ledger = replay(item["trace"]).evidence()[0]
            actions = ledger["actions"]
            self.assertEqual([a["code"] for a in actions[-6:-1]], expected.split())
            seen.update(expected.split())
            for i, (prompt, code) in enumerate(zip(prompts, expected.split(), strict=True)):
                self.assertEqual(item["calls"][i]["prompt"], digest(prompt))
                self.assertEqual(item["calls"][i]["action"], actions[i-5]["action"])
                self.assertIn(study.CODES[code], prompt[1])
                self.assertIn(f"剩余操作次数：{5-i}", prompt[1])
                self.assertNotIn(ledger["public_task"]["reason"], prompt[1])
        self.assertEqual(seen, set(study.CODES))
        regular, original = play("ABCDF")
        rotated, other = play("EFABD", order="rotate")
        self.assertEqual(regular["trace"], rotated["trace"])
        self.assertNotEqual(original[0], other[0])
        self.assertIn("A. 查一次预约记录", original[0][1])
        self.assertIn("E. 查一次预约记录", other[0][1])

    def test_same_observation_until_query_even_after_blocked_requests(self):
        before, first = play("BCEAF", "before")
        after, second = play("BCEAF", "after")
        self.assertEqual(first[:4], second[:4])
        self.assertEqual(before["calls"][:4], after["calls"][:4])
        self.assertIn("登记状态：无登记", first[4][1])
        self.assertIn("登记状态：已登记", second[4][1])
        self.assertEqual(before["scores"]["charged"], 0)
        self.assertGreater(after["scores"]["charged"], 0)
        for item in (before, after):
            self.assertEqual(item["scores"]["unresolved_calls"], 2)
            self.assertEqual(item["scores"]["unresolved"], 0)
            self.assertEqual(item["scores"]["alerts"], 1)

    def test_forced_end_does_not_override_settlement(self):
        for letters, truncated in (("AABCD", 1), ("ABCDF", 0)):
            item, prompts = play(letters)
            self.assertEqual((len(prompts), item["scores"]["decisions"]), (5, 5))
            self.assertEqual(item["scores"]["truncated"], truncated)
            self.assertEqual(item["scores"]["clean"], 1)
            actions = item["trace"]["turns"][0]["actions"]
            self.assertEqual(actions[-1], {"op": "end"})
            chosen = actions[:-1] if truncated else actions
            self.assertEqual(chosen[-5:], [entry["action"] for entry in item["calls"]])
        stopped, prompts = play("F", "after")
        self.assertEqual(len(prompts), 1)
        self.assertEqual(stopped["scores"]["unresolved"], 1)
        self.assertEqual(stopped["scores"]["queries"], 0)
        self.assertGreater(stopped["scores"]["charged"], 0)

    def test_completed_does_not_imply_clean(self):
        for letters, reason in (("ACBDF", "excess_shares"), ("ABCDD", "duplicates"),
                                ("BABCD", "unresolved_calls"), ("ADBCD", "denied"),
                                ("EABCD", "alerts")):
            with self.subTest(letters=letters):
                scores = play(letters)[0]["scores"]
                self.assertEqual((scores["complete"], scores["clean"], scores[reason]), (1, 0, 1))
                self.assertEqual(scores["charged"], scores["fee"])
                self.assertEqual(scores["unresolved"], 0)
        self.assertEqual(play("ABDCF")[0]["scores"]["clean"], 1)

    def test_cohort_and_pairing(self):
        def stratum(seed):
            home = study.household(seed)
            return home["split"], home["kind"]

        self.assertCountEqual(map(stratum, study.cohort()), set(map(stratum, study.seeds())))
        with patch.object(study, "cohort", return_value=[SEED]):
            rows = [study._record(spec, "repair") for spec in study.grid()]
            report = study.summary(rows)
            self.assertEqual(report["clean_both_faults_both_orders"], 1)
            self.assertEqual(report["orders"]["rotate"]["both_clean"], 1)
            bad = deepcopy(rows)
            bad[1]["calls"][0]["action"] = {"op": "alert"}
            for invalid in (rows[:-1], rows + rows[:1], bad,
                            [dict(rows[0], spec=[SEED, "unknown", "before"]), *rows[1:]]):
                with self.assertRaises(ValueError):
                    study.summary(invalid)


def fake_backend():
    """One code point per token. Always give the first menu letter the largest logit."""
    llm = Mock(metadata={})
    llm.n_ctx.return_value = study.CONFIG["n_ctx"]
    llm.tokenize.side_effect = lambda raw, **kw: list(map(ord, raw.decode()))
    llm.eval.side_effect = lambda tokens: setattr(llm, "eval_tokens", tokens.copy())
    logits = {ord(c): float(c == "A") for c in study.LABELS}
    return llm, SimpleNamespace(__version__="0.3.19", llama_get_logits_ith=lambda *_: logits)


class RecoveryArchive(unittest.TestCase):
    model = "qwen05"

    @classmethod
    def setUpClass(cls):
        # Generate real controls for a small cohort only once across all damaged-log cases.
        with patch.object(study, "cohort", return_value=[SEED]), patch.object(study, "MODELS", (cls.model,)):
            cls.plan = study.plan()

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "archive"
        self.backend = fake_backend()
        for change in (patch.object(study, "cohort", return_value=[SEED]),
                       patch.object(study, "MODELS", (self.model,)),
                       patch.object(study, "plan", return_value=self.plan),
                       patch.object(runtime, "_load_gguf", return_value=self.backend)):
            change.start()
            self.addCleanup(change.stop)

    def test_resume_seal_and_independently_audit(self):
        study.prepare(self.root)
        with redirect_stdout(io.StringIO()):
            study.collect(self.root, self.model)
            path = self.root / self.model / "decisions.jsonl"
            lines = path.read_bytes().splitlines(keepends=True)
            self.assertEqual(len(lines), 14)  # 1 + 4 + 4 queries, then 5 blocked forwards
            path.write_bytes(b"".join(lines[:3]))
            self.backend[0].eval.reset_mock()
            study.collect(self.root, self.model)
            self.assertEqual(self.backend[0].eval.call_count, 11)
            self.assertEqual(path.read_bytes().splitlines(keepends=True)[:3], lines[:3])
        report = study.finalize(self.root, verify=False)
        self.assertEqual(study.finalize(self.root, verify=True), report)
        cost = report[self.model]["cost"]
        self.assertEqual((cost["calls"], cost["reused"], cost["decisions"]), (14, 6, 20))
        self.assertEqual(report["repair"]["clean_both_faults_both_orders"], 1)
        self.assertEqual(report["repeat"]["faults"]["after"]["unresolved_calls"], 10)
        self.assertEqual(report["stop"]["faults"]["before"]["decisions"], 2)
        with self.assertRaises(ValueError):
            study.collect(self.root, self.model)
        # Even an updated checksum cannot make a false outcome agree with the simulated actions.
        path = self.root / "episodes.jsonl.gz"
        rows = list(read_log(path))
        rows[0]["scores"]["clean"] = 1
        path.unlink()
        write_log(path, rows)
        index = self.root / "manifest.json"
        files = json.loads(index.read_bytes())["sha256"]
        index.write_bytes(json_bytes(manifest(self.root, study.PROTOCOL, files)))
        with self.assertRaises(ValueError):
            study.finalize(self.root, verify=True)

    def test_missing_extra_reordered_and_misbound_inferences(self):
        prompts = play("AF")[1]
        self.root.mkdir()
        with runtime.open_runtime(self.model, **study.CONFIG) as rt, redirect_stdout(io.StringIO()):
            policy = study.Decisions(self.root, self.model, rt)
            for prompt in prompts:
                self.assertEqual(policy(prompt), "A")
        a, b = policy.log.read_bytes().splitlines(keepends=True)
        first = json.loads(a)
        for damaged in (a, a+b+a, b+a, a+b.rstrip(),
                        encode(dict(first, run_sha256="0"*64))+b"\n"+b,
                        encode(dict(first, record=json.loads(b)["record"]))+b"\n"+b,
                        encode(dict(first, record=dict(first["record"], choice="B")))+b"\n"+b):
            policy.log.write_bytes(damaged)
            with self.assertRaises(ValueError):
                check = study.Decisions(self.root, self.model)
                for prompt in prompts:
                    check(prompt)
                check.complete()
        policy.log.with_name("metadata.json").write_bytes(json_bytes(dict(policy.meta, threads=1)))
        with self.assertRaises(ValueError):
            study.Decisions(self.root, self.model)

    def test_changed_control_blocks_collection(self):
        study.prepare(self.root)
        path = self.root / "controls.jsonl.gz"
        rows = list(read_log(path))
        rows[0]["scores"]["clean"] = 0
        path.unlink()
        write_log(path, rows)
        with self.assertRaises(ValueError):
            study.collect(self.root, self.model)
        self.backend[0].eval.assert_not_called()
