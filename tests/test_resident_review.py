"""All ballots here are synthetic fixtures generated in a temporary directory."""
from collections import Counter
from datetime import date, timedelta
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest

from study import resident_review as r


def form(root, role):
    html = (root / f"{role}.html").read_text(encoding="utf8")
    return json.loads(html.split("const form=", 1)[1].split(", votes=[]", 1)[0])


def ballot(root, role):
    data = form(root, role)
    return dict(form=data, consent=True,
                votes=[dict(code=c["code"], reading="confirm", realism="natural", actions=["assign", "wait"])
                       for c in data["cards"]])


def update(response, text, **fields):
    i = [card["text"] for card in response["form"]["cards"]].index(text)
    response["votes"][i].update(**fields)


def save(file, data):
    file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class ResidentReview(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "review"
        self.out = self.root / "first"
        r.main(["prepare", str(self.root), "--group", "1"])
        self.a, self.b = [self.root / f"{role}-return.json" for role in "AB"]

    def test_frozen_grid_exact_wording_and_concealment(self):
        groups = r.groups()
        self.assertEqual(list(map(len, groups.values())), [16]*4)
        self.assertEqual(len(set().union(*groups.values())), 64)
        banks = {"script": r.scripted(), **{s: r.voices.read(r.ARCHIVE, s)[0] for s in r.voices.SPEAKERS}}
        origins = []
        for items in groups.values():
            self.assertEqual(Counter(v[0][0] for v in items.values()), {"script": 6, "qwen05": 4, "qwen3b": 6})
            for text, cells in items.items():
                for source, style, intent in cells:
                    self.assertEqual(text, banks[source]["zh"][style][intent])
                    origins.append((source, style, intent))
        self.assertEqual(len(origins), 72)
        self.assertEqual(len(set(origins)), 72)
        a, b = [form(self.root, role) for role in "AB"]
        for p in (a, b):
            self.assertCountEqual((c["text"] for c in p["cards"]), groups[1])
            self.assertTrue(all(set(c) == {"code", "text"} for c in p["cards"]))
            html = (self.root / f"{p['role']}.html").read_text(encoding="utf-8")
            for word in ('"group"', '"script"', "qwen05", "qwen3b", "nonce", "http:", "https:",
                         "innerHTML", "expected", "prompt_sha256", '"style"', '"intent"'):
                self.assertNotIn(word, html)
        self.assertNotEqual([c["text"] for c in a["cards"]], [c["text"] for c in b["cards"]])
        self.assertNotEqual(a["code"], b["code"])
        self.assertEqual(a["options"]["reading"], b["options"]["reading"][::-1])

    def test_neutral_ballot_cannot_be_mixed_with_earlier_wording(self):
        from study import distribution

        groups = r.groups()
        key = r._key(1, "demo", None, "0"*32, groups[1], version=r.LEGACY_VERSION)
        new = r._key(1, "demo", None, "0"*32, groups[1])
        self.assertNotEqual(key["design"], new["design"])
        self.assertNotEqual(key["version"], new["version"])
        for role in ("A", "B", "J"):
            prior = "earlier" if role == "J" else None
            old = r.packet(key, role, groups[1], prior)
            current = r.packet(new, role, groups[1], prior)
            self.assertNotEqual(old["code"], current["code"])
            self.assertEqual(dict(current["options"]["reading"]), r.OPTIONS["reading"])
            self.assertEqual(dict(old["options"]["reading"]), r.LEGACY_OPTIONS["reading"])
            for version in (old, current):
                page, _ = distribution._participant_page(r, version, key["nonce"])
                self.assertEqual(dict(page["options"]["reading"]), r.OPTIONS["reading"])
        with self.assertRaisesRegex(ValueError, "ballot version"):
            r._key(1, "demo", None, "0"*32, groups[1], version="other")

    def test_member_judge_order_uses_batch_not_the_direction_of_votes(self):
        for group, cells in r.groups().items():
            layouts = set()
            for number in range(8):
                key = r._key(group, "demo", None, f"{number:032x}", cells)
                a, b = (r.packet(key, role, cells) for role in "AB")
                j = r.packet(key, "J", cells, "votes")
                changed = r.packet(key, "J", reversed(cells), "swapped")
                original = r.packet(key, "J", cells, "votes", original_member_order=True)
                self.assertEqual(original["options"], a["options"])
                self.assertEqual(j["options"], changed["options"])
                self.assertEqual(len({p["code"] for p in (a, b, j, changed, original)}), 5)
                self.assertEqual(len({c["code"] for p in (j, changed, original)
                                      for c in p["cards"]}), 3 * len(cells))
                texts = [c["text"] for c in j["cards"]]
                layouts.add(tuple(texts))
                self.assertEqual(texts, [c["text"] for c in changed["cards"]])
                fewer = r.packet(key, "J", list(cells)[::2], "partial")
                self.assertEqual([t for t in texts if t in list(cells)[::2]],
                                 [c["text"] for c in fewer["cards"]])
                for field, choices in j["options"].items():
                    self.assertEqual(dict(choices), r.OPTIONS[field])
                    self.assertEqual(len({p["options"][field][0][0] for p in (a, b, j)}), 3)
            self.assertGreater(len(layouts), 1)

    def test_changing_members_votes_invalidates_return_but_preserves_presentation(self):
        answers = {role: ballot(self.root, role) for role in "AB"}
        texts = list(r.groups()[1])[:5]

        def prepare(folder, reverse):
            for role, path in zip("AB", (self.a, self.b), strict=True):
                for text in texts:
                    update(answers[role], text, reading="stop" if (role == "A") == reverse else "ask")
                save(path, answers[role])
            summary = r.score(self.root, self.a, self.b, folder)
            self.assertEqual(summary["member_judge_order"], r.JUDGE_ORDER)
            self.assertEqual(summary["judge_items"], len(texts))
            return ballot(folder, "J")

        first = prepare(self.out, False)
        later = prepare(self.root / "later", True)
        left, right = first["form"], later["form"]
        self.assertEqual([c["text"] for c in left["cards"]], [c["text"] for c in right["cards"]])
        self.assertEqual(left["options"], right["options"])
        self.assertNotEqual(left["code"], right["code"])
        reply = self.root / "judge.json"
        save(reply, first)
        with self.assertRaisesRegex(ValueError, "wrong form"):
            r.score(self.root, self.a, self.b, self.root / "wrong", judge=reply)
        save(reply, later)
        self.assertTrue(r.score(self.root, self.a, self.b, self.root / "valid", judge=reply)["judge_returned"])

    def test_existing_originals_keep_their_identity(self):
        old = self.root / "old"
        old.mkdir()
        cells = r.groups()[1]
        key = r._key(1, "demo", None, "a"*32, cells, version=r.LEGACY_VERSION)
        r._save(old / "admin.json", key)
        for role in ("A", "B"):
            r._page(old, r.packet(key, role, cells))
            save(old / (role + ".json"), ballot(old, role))
        summary = r.score(old, old / "A.json", old / "B.json", old / "report")
        self.assertEqual(summary["version"], r.LEGACY_VERSION)
        save(self.b, ballot(self.root, "B"))
        with self.assertRaisesRegex(ValueError, "wrong form"):
            r.score(old, old / "A.json", self.b, old / "mixed")

    def test_duplicate_text_is_one_judgment_with_multiple_origins(self):
        group = next(i for i, items in r.groups().items() if "好的，我明白了。" in items)
        root = self.root / "copy"
        r.prepare(root, group)
        for role, file in (("A", self.a), ("B", self.b)):
            data = ballot(root, role)
            update(data, "好的，我明白了。", reading="ask", actions=[])
            save(file, data)
        summary = r.score(root, self.a, self.b, self.out)
        self.assertEqual(summary["pre_adjudication"]["reading"]["compared"], 16)
        self.assertEqual(summary["pre_adjudication"]["actions"]["mean_jaccard"], 1.0)
        self.assertFalse((self.out / "J.html").exists())
        measured = summary["by_source"]["initial"]["qwen05"]
        self.assertEqual(measured["distinct_messages"], 4)
        self.assertEqual(measured["messages"]["ambiguous_origin"], 1)
        self.assertEqual(measured["messages"]["compared"], 3)
        self.assertEqual(measured["reading_by_prompt"]["check"]["ask"], 2)
        self.assertEqual(measured["reading_by_prompt"]["space"]["ask"], 1)
        self.assertEqual(measured["actions"]["none"], 1)
        self.assertEqual(measured["realism"]["natural"], 4)
        self.assertEqual(summary["status"], "demonstration_only")
        self.assertFalse(summary["verified_human_participation"])
        with self.assertRaises(FileExistsError):
            r.score(root, self.a, self.b, self.out)

    def test_adjudication_keeps_initial_labels_and_never_replaces_missing_data(self):
        a, b = (ballot(self.root, role) for role in "AB")
        first, second, third, fourth = [c["text"] for c in a["form"]["cards"][:4]]
        update(a, first, actions=["wait"])
        update(b, first, reading="ask", actions=["alternate"])
        update(a, second, reading="unknown", realism=None)
        update(b, third, actions=["wait", "assign"])
        update(a, fourth, reading="stop")
        update(b, fourth, reading="stop")
        save(self.a, a)
        save(self.b, b)
        pre = r.score(self.root, self.a, self.b, self.out)
        self.assertEqual(pre["judge_items"], 1)
        j = ballot(self.out, "J")
        self.assertEqual(dict(j["form"]["options"]["reading"]),
                         {"confirm": "已经答应", "ask": "还没决定", "stop": "这次不接"})
        self.assertEqual([c["text"] for c in j["form"]["cards"]], [first])
        self.assertFalse({"A", "B", "answers", "judge_items"} & j["form"].keys())
        update(j, first, reading="ask", actions=["assign"], realism="revise")
        judge = self.root / "J-return.json"
        save(judge, j)
        final = self.root / "final"
        post = r.score(self.root, self.a, self.b, final, judge=judge)
        self.assertEqual(pre["pre_adjudication"], post["pre_adjudication"])
        self.assertEqual(pre["by_source"]["initial"], post["by_source"]["initial"])
        self.assertEqual(post["decisions"]["actions"]["unresolved"], 1)
        self.assertEqual(post["decisions"]["reading"]["adjudicated"], 1)
        items = {row["text"]: row for row in map(json.loads, (final / "items.jsonl").read_bytes().splitlines())}
        self.assertEqual(items[first]["verdict"]["reading"]["value"], "ask")
        self.assertEqual(items[first]["verdict"]["realism"]["value"], "natural")
        self.assertEqual(items[second]["verdict"]["reading"]["status"], "unclear")
        self.assertEqual(items[second]["verdict"]["realism"]["status"], "skipped")
        self.assertIn("A_reading_action_tension", items[fourth]["review"])
        update(a, second, realism="natural")
        save(self.a, a)
        with self.assertRaises(ValueError):
            r.score(self.root, self.a, self.b, self.root / "mixed", judge=judge)

    def test_explicit_skips_and_invalid_ballots(self):
        for role, file in (("A", self.a), ("B", self.b)):
            data = ballot(self.root, role)
            for row in data["votes"]:
                row.update(reading=None, actions=None, realism=None)
            save(file, data)
        result = r.score(self.root, self.a, self.b, self.out)
        self.assertEqual(result["status"], "empty")
        self.assertIsNone(result["pre_adjudication"]["reading"]["agreement"])
        for edit in (
            lambda d: d.update(consent=1),
            lambda d: d.update(contact="extra"),
            lambda d: d["form"].update(code="wrong"),
            lambda d: d["form"]["cards"][0].update(text="edited"),
            lambda d: d["votes"].reverse(),
            lambda d: d["votes"].pop(),
            lambda d: d["votes"][0].update(actions=["wait", "wait"]),
            lambda d: d["votes"][0].update(actions=[{}]),
            lambda d: d["votes"][0].update(reading=False),
            lambda d: d["votes"][0].update(realism="stop"),
        ):
            data = ballot(self.root, "A")
            edit(data)
            save(self.a, data)
            with self.assertRaises(ValueError):
                r.score(self.root, self.a, self.b, self.root / "bad")
        save(self.a, ballot(self.root, "A"))
        other = self.root / "other"
        r.prepare(other, 1)
        for root, a in ((other, self.a), (self.root, self.b)):
            with self.assertRaises(ValueError):
                r.score(root, a, self.b, self.root / "bad")
        with self.assertRaises(ValueError):
            r.score(self.root, self.a, self.b, self.root / "bad", mode="human")
        self.assertFalse((self.root / "bad").exists())

    def test_participant_mode_does_not_assert_provenance(self):
        path = self.root / "declared"
        with self.assertRaisesRegex(ValueError, "participant data"):
            r._private("human", r.ROOT / "results" / "visible")
        with self.assertRaises(ValueError):
            r.prepare(path, 1, mode="human")
        cutoff = (date.today() + timedelta(days=7)).isoformat()
        r.prepare(path, 1, mode="human", keep_until=cutoff)
        a, b = (ballot(path, role) for role in "AB")
        self.assertEqual(a["form"]["keep_until"], cutoff)
        save(self.a, a)
        save(self.b, b)
        summary = r.score(path, self.a, self.b, self.out, mode="human")
        self.assertIn("unverified", summary["status"])
        self.assertFalse(summary["verified_human_participation"])

    def test_changed_evidence_is_rejected(self):
        copy = self.root / "archive"
        copytree(r.ARCHIVE, copy)
        log = copy / "qwen05" / "utterances.jsonl"
        log.write_bytes(log.read_bytes().replace("好的".encode(), "改过".encode(), 1))
        with self.assertRaises(ValueError):
            r.prepare(self.out, 2, archive=copy)
        self.assertFalse(self.out.exists())
