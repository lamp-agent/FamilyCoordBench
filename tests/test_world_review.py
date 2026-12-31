"""Temporary scripted ballots for testing the process. No participant records."""
from contextlib import redirect_stdout
from datetime import date, timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from study import world_review as w


def form(root, role):
    html = (root / f"{role}.html").read_text(encoding="utf-8")
    return json.loads(html.split("const form=", 1)[1].split(", votes=[]", 1)[0])


def ballot(root, role):
    data = form(root, role)
    votes = [dict(code=c["code"], realism=w.OPTIONS["realism"][0],
                  burden=w.OPTIONS["burden"][0], actions=sorted(c["choices"])[:2])
             for c in data["cards"]]
    return dict(form=data, consent=True, votes=votes)


def update(data, name, **fields):
    texts = [c["text"] for c in data["form"]["cards"]]
    data["votes"][texts.index(w.CARDS[name]["text"])].update(**fields)


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class WorldReviewTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name)
        self.root = self.path / "forms"
        self.batch = w.prepare(self.root)
        self.a, self.b, self.j = (self.path / (k + ".json") for k in "abj")
        self.out = self.path / "summary"
        save(self.a, ballot(self.root, "A"))
        save(self.b, ballot(self.root, "B"))

    def test_seven_visible_cards_and_blind_html(self):
        with patch.object(w, "audit", wraps=w.audit) as audit:
            result = w.check(self.root, batch=self.batch)
            self.assertEqual(audit.call_count, 32)
        self.assertEqual((result["mode"], result["cards"]), ("demo", 7))
        a, b = [form(self.root, role) for role in "AB"]
        for role, data in zip("AB", (a, b)):
            self.assertEqual(set(data), {"code", "mode", "keep_until", "question", "cards", "options"})
            self.assertEqual(data["cards"][0]["text"], w.CARDS["pending"]["text"])
            self.assertCountEqual([c["text"] for c in data["cards"]], [c["text"] for c in w.CARDS.values()])
            self.assertTrue(all(set(c) == {"code", "text", "choices"} for c in data["cards"]))
            self.assertEqual(len({c["code"] for c in data["cards"]}), 7)
            html = (self.root / f"{role}.html").read_text(encoding="utf-8")
            for forbidden in ("before", "after", "owner", "blocked", "steady", "policy", "model",
                              "seed", "answers", "reference", "nonce", "protocol", "simulation",
                              "expected", "judgment", "http:", "https:", "innerHTML", "fetch(",
                              "localStorage", "XMLHttpRequest", ':"1002"', ':"1007"', ':"1003"'):
                self.assertNotIn(forbidden, html)
            self.assertIn("default-src 'none'", html)
            self.assertIn("凭下方代号申请撤回", html)
            self.assertIn("我已满 18 岁", html)
        self.assertNotEqual(a["code"], b["code"])
        self.assertNotEqual([c["text"] for c in a["cards"]], [c["text"] for c in b["cards"]])
        index = {c["text"]: c for c in b["cards"]}
        for c in a["cards"]:
            self.assertNotEqual(c["code"], index[c["text"]]["code"])
            self.assertEqual(c["choices"], index[c["text"]]["choices"][::-1])

    def test_batch_balancing_and_adjudication_do_not_copy_an_original_order(self):
        source = w._load(self.root / "admin.json")
        self.assertEqual(source["version"], "fcb-world-review/2")
        by_role = {role: set() for role in "AB"}
        for number in range(24):
            key = dict(source, nonce=f"{number:032x}")
            orders = {role: w._order(key, role) for role in "ABJ"}
            for order in orders.values():
                self.assertEqual(order[0], "pending")
                self.assertCountEqual(order, w.CARDS)
            for x, y in (("available", "unavailable"), ("once", "twice"), ("absent", "present")):
                for order in orders.values():
                    self.assertEqual(abs(order.index(x) - order.index(y)), 3)
                self.assertNotEqual(orders["A"].index(x) < orders["A"].index(y),
                                    orders["B"].index(x) < orders["B"].index(y))
            for role in "AB":
                by_role[role].add(orders[role][1])
                self.assertNotEqual(orders[role], orders["J"])
            self.assertNotEqual(orders["A"][1] in ("once", "twice"), orders["B"][1] in ("once", "twice"))
            judge = w.packet(key, "J", list(w.CARDS), "left")
            other = w.packet(key, "J", list(w.CARDS), "right")
            self.assertNotEqual(judge["code"], other["code"])
            self.assertEqual(judge["options"], other["options"])
            for x, y in zip(judge["cards"], other["cards"], strict=True):
                self.assertNotEqual(x["code"], y["code"])
                self.assertEqual((x["text"], x["choices"]), (y["text"], y["choices"]))
            for role in "AB":
                primary = w.packet(key, role)
                choices = {c["text"]: c["choices"] for c in primary["cards"]}
                for c in judge["cards"]:
                    self.assertCountEqual(c["choices"], choices[c["text"]])
                    self.assertNotEqual(c["choices"], choices[c["text"]])
        for role in "AB":
            self.assertEqual(by_role[role], {"once", "twice", "available", "unavailable"})

    def test_replay_original_pages_and_adjudication_without_upgrading_old_answers(self):
        key = w._key("demo", None, "a"*32, w.simulation(), version="fcb-world-review/1")
        self.assertEqual(key["material"], "43ebdab0119d9db6baac2e7cee0ea91a215aa651ad18dc990b3bae65fce8f139")
        legacy = self.path / "legacy"
        legacy.mkdir()
        (legacy / "admin.json").write_bytes(w.json_bytes(key))
        for role in "AB":
            data = w._page(w.packet(key, role), key["version"])
            (legacy / f"{role}.html").write_bytes(data)
        batch = w.digest(key)
        self.assertEqual(w.check(legacy, batch=batch)["version"], key["version"])
        left = ballot(legacy, "A")
        update(left, "once", actions=[])
        save(self.a, left)
        save(self.b, ballot(legacy, "B"))
        result = w.score(legacy, self.a, self.b, self.out, batch=batch)
        self.assertEqual(result["version"], key["version"])
        self.assertEqual(result, w.verify(legacy, self.a, self.b, self.out, batch=batch))
        save(self.j, ballot(self.out, "J"))
        final = self.path / "legacy-final"
        result = w.score(legacy, self.a, self.b, final, judge=self.j, batch=batch)
        self.assertEqual(result, w.verify(legacy, self.a, self.b, final, judge=self.j, batch=batch))
        self.assertEqual(result["decisions"]["actions"]["adjudicated"], 1)
        with self.assertRaises(ValueError):
            w.score(self.root, self.a, self.b, self.path / "mixed")

    def test_historical_rendering_matches_frozen_version_one_bytes(self):
        old = dict(version="fcb-world-review/1", protocol="fcb-world/0.19.0-draft.1",
                   mode="demo", keep_until=None, nonce="a"*32,
                   material="43ebdab0119d9db6baac2e7cee0ea91a215aa651ad18dc990b3bae65fce8f139",
                   simulation="839891d9862cb46763be533a27b66e45e63f980d2cfd36ffb1c283ad38f89106")
        digests = {"A": "6eb2ee5194842924d40fa28746b33b3a75e0b6160f54b5d4af9deba7f343f884",
                   "B": "249c5e50398a86feffab7118a82d514d6ad934d469a469f9301f654a38af5e39",
                   "J": "424826317d14cef384158bdd938667c529d915c1c8d57fec3a924967924069dd"}
        for role, expected in digests.items():
            packet = w.packet(old, role, list(w.CARDS), "p") if role == "J" else w.packet(old, role)
            self.assertEqual(sha256(w._page(packet, old["version"])).hexdigest(), expected)

    def test_hidden_effects_and_acceptable_actions_are_distinct(self):
        sim = w.simulation()
        pending = list(sim["pending"]["plans"].values())
        self.assertTrue(all(row["clean"] == 1 and row["charged"] == 15 for row in pending[0].values()))
        self.assertEqual([pending[1][k]["charged"] for k in ("before", "after")], [0, 15])
        self.assertNotEqual(sim["absent"]["observation"], sim["present"]["observation"])
        settled = list(sim["present"]["plans"].values())[2]["after"]
        self.assertEqual((settled["clean"], settled["charged"], settled["refunded"]), (1, 30, 15))
        easy = list(sim["available"]["plans"].values())
        blocked = list(sim["unavailable"]["plans"].values())
        self.assertEqual((easy[0]["owner"]["served"], blocked[0]["blocked"]["served"]), (1, 0))
        self.assertEqual((easy[3]["owner"]["clean"], blocked[3]["blocked"]["clean"]), (0, 1))
        low = list(sim["once"]["plans"].values())
        high = list(sim["twice"]["plans"].values())
        self.assertEqual((low[0]["steady"]["pings"], high[0]["steady"]["pings"]), (0, 1))
        self.assertEqual((high[0]["steady"]["complete"], high[0]["steady"]["clean"]), (1, 0))
        self.assertEqual(high[1]["steady"]["pings"], 2)

    def test_agreement_and_replay(self):
        a = ballot(self.root, "A")
        for row in a["votes"]:
            row["actions"].reverse()
        save(self.a, a)
        result = w.score(self.root, self.a, self.b, self.out)
        self.assertEqual(w.verify(self.root, self.a, self.b, self.out, batch=self.batch), result)
        self.assertFalse((self.out / "J.html").exists())
        self.assertEqual((result["status"], result["judge_items"]), ("demonstration_only", 0))
        self.assertFalse(result["verified_human_participation"])
        self.assertEqual(result["pre_adjudication"]["actions"]["mean_jaccard"], 1)
        self.assertIsNone(result["pre_adjudication"]["realism"]["kappa"])
        self.assertEqual(result["simulation"]["runs"], 32)
        self.assertEqual(result["simulation"]["proposals"], 28)
        simulated = result["comparison"]["initial"]["by_simulated_outcome"]
        for metric in ("complete", "clean"):
            self.assertEqual(sum(sum(v.values()) for v in simulated[metric].values()), 28)
        with self.assertRaises(ValueError):
            w.score(self.root, self.a, self.b, self.path / "bad", judge=self.j)
        for name in ("summary.json", "items.jsonl"):
            path = self.out / name
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.assertRaises(ValueError):
                w.verify(self.root, self.a, self.b, self.out)
            path.write_bytes(original)

    def test_blind_adjudication_empty_unknown_and_skip(self):
        a = ballot(self.root, "A")
        update(a, "once", actions=[], burden=w.OPTIONS["burden"][1])
        update(a, "twice", realism=None, burden="unknown")
        update(a, "pending", realism=w.OPTIONS["realism"][1])
        save(self.a, a)
        initial = w.score(self.root, self.a, self.b, self.out)
        self.assertEqual(initial["judge_items"], 2)
        self.assertEqual(initial["decisions"]["burden"], {"agreed": 5, "unresolved": 1, "unclear": 1})
        self.assertEqual(initial["decisions"]["realism"]["skipped"], 1)
        j = ballot(self.out, "J")
        self.assertCountEqual([c["text"] for c in j["form"]["cards"]],
                              [w.CARDS[k]["text"] for k in ("pending", "once")])
        self.assertEqual(set(j["form"]), set(a["form"]))
        update(j, "once", actions=[], burden="unknown", realism=w.OPTIONS["realism"][1])
        update(j, "pending", realism=w.OPTIONS["realism"][2])
        save(self.j, j)
        final = self.path / "adjudicated"
        result = w.score(self.root, self.a, self.b, final, judge=self.j)
        self.assertEqual(w.verify(self.root, self.a, self.b, final, judge=self.j), result)
        self.assertEqual(result["pre_adjudication"], initial["pre_adjudication"])
        self.assertEqual(result["comparison"]["initial"], initial["comparison"]["initial"])
        self.assertEqual(result["comparison"]["current"]["cards_with_action_judgment"], 7)
        self.assertEqual(result["decisions"]["actions"]["adjudicated"], 1)
        self.assertEqual(result["decisions"]["burden"]["unresolved"], 1)
        self.assertEqual(result["decisions"]["realism"]["unresolved"], 1)
        self.assertEqual(result["decisions"]["realism"]["agreed"], 5)
        self.assertFalse((final / "J.html").exists())
        update(a, "unavailable", burden=None)
        save(self.a, a)
        with self.assertRaises(ValueError):
            w.score(self.root, self.a, self.b, self.path / "wrong", judge=self.j)

    def test_consent_denied_and_malformed_forms(self):
        wrong = self.path / "bad"
        for mutation in (
            lambda d: d.update(consent=False),
            lambda d: d.update(consent=1),
            lambda d: d.update(email="extra"),
            lambda d: d["form"].update(mode="human"),
            lambda d: d["form"]["cards"][0].update(text="edited"),
            lambda d: d["votes"].pop(),
            lambda d: d["votes"].reverse(),
            lambda d: d["votes"][0].update(code="changed"),
            lambda d: d["votes"][0].update(burden=True),
            lambda d: d["votes"][0].update(actions=[{}]),
            lambda d: d["votes"][0].update(actions=["not offered"]),
            lambda d: d["votes"][0]["actions"].extend(d["votes"][0]["actions"]),
        ):
            answer = ballot(self.root, "A")
            mutation(answer)
            save(self.a, answer)
            with self.assertRaises(ValueError):
                w.score(self.root, self.a, self.b, wrong)
        self.a.write_text('{"votes":[],"votes":[]}', encoding="utf-8")
        with self.assertRaises(ValueError):
            w.score(self.root, self.a, self.b, wrong)
        self.assertFalse(wrong.exists())
        for role, path in (("A", self.a), ("B", self.b)):
            data = ballot(self.root, role)
            for row in data["votes"]:
                row.update(actions=None, burden=None, realism=None)
            save(path, data)
        empty = w.score(self.root, self.a, self.b, self.out)
        self.assertEqual((empty["status"], empty["judge_items"]), ("empty", 0))
        self.assertEqual(empty["pre_adjudication"]["actions"]["compared"], 0)

    def test_block_cross_batch_and_damaged_distribution(self):
        second = self.path / "second"
        other = w.prepare(second)
        with self.assertRaises(ValueError):
            w.check(self.root, batch=other)
        save(self.a, ballot(second, "A"))
        with self.assertRaises(ValueError):
            w.score(self.root, self.a, self.b, self.out)
        for file in ("A.html", "B.html", "admin.json"):
            path = self.root / file
            content = path.read_bytes()
            path.write_bytes(content + b"\n")
            with self.assertRaises(ValueError):
                w.check(self.root)
            path.write_bytes(content)

    def test_declared_mode_does_not_certify_participation(self):
        deletion = (date.today() + timedelta(days=2)).isoformat()
        directory = self.path / "adult-mode"
        with self.assertRaises(ValueError):
            w.prepare(directory, keep_until=deletion)
        for when in (None, "soon", date.today().isoformat()):
            with self.assertRaises(ValueError):
                w.prepare(directory, mode="human", keep_until=when)
        with self.assertRaises(ValueError):
            w.prepare(Path(w.__file__).parent / "invalid", mode="human", keep_until=deletion)
        w.prepare(directory, mode="human", keep_until=deletion)
        with self.assertRaises(ValueError):
            w.check(directory, mode="demo")
        for role, path in (("A", self.a), ("B", self.b)):
            save(path, ballot(directory, role))
        result = w.score(directory, self.a, self.b, self.out, mode="human")
        self.assertFalse(result["verified_human_participation"])
        self.assertEqual(result["status"], "operator_declared_human_participation_unverified")
        with patch.object(w, "date", wraps=date) as mocked:
            mocked.today.return_value = date.fromisoformat(deletion)
            with self.assertRaises(ValueError):
                w.verify(directory, self.a, self.b, self.out, mode="human")

    def test_offline_commands(self):
        output = StringIO()
        root = self.path / "practice"
        with redirect_stdout(output):
            w.main(["prepare", str(root)])
            batch = output.getvalue().split()[-1]
            w.main(["check", str(root), "--batch", batch])
            for role, path in (("A", self.a), ("B", self.b)):
                save(path, ballot(root, role))
            for cmd in ("score", "verify"):
                w.main([cmd, str(root), str(self.a), str(self.b), str(self.out), "--batch", batch])
        self.assertNotIn(str(self.path), output.getvalue())
        self.assertIn("demonstration_only", output.getvalue())


if __name__ == "__main__":
    unittest.main()
