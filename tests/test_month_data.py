"""Small sealed month built from synthetic reply policies, with no model files."""

from __future__ import annotations

import json
import unittest
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.analysis import month_data as month
from familycoordbench.experiments import carryover as study
from familycoordbench.records import (
    encode,
    json_bytes,
    manifest,
    read_log,
    store,
    write_log,
)
from familycoordbench.world.agenda import schedule
from familycoordbench.world.traces import record

MODEL = study.GGUF[0]


def seal(folder):
    snapshot = manifest(folder, study.PROTOCOL, study.FILES)
    (folder / "manifest.json").write_bytes(json_bytes(snapshot))


def change_log(root, name, change):
    folder = root / "carryover"
    path = folder / name
    rows = list(read_log(path, limit=month.LIMIT))
    change(rows)
    temp = root / "changed.gz"
    write_log(temp, rows)
    path.write_bytes(temp.read_bytes())
    seal(folder)


def fixture(root, cache):
    """Use two real household schedules and a reply-only intervention."""
    spec = study.prepare(root / "carryover")
    source = root / "intentions"
    source.mkdir()
    store(source / "plan.json", study.intentions.plan())
    store(source / "results.json", {"fixture": True})
    store(source / "manifest.json", study.intentions._manifest(source))
    folder = root / "carryover"
    binding = sha256((source / "manifest.json").read_bytes()).hexdigest()
    store(folder / "sources.json", {"intentions_sha256": binding, "script_sha256": spec["script_sha256"]})
    totals = study._study(folder, spec["cohort"], spec["models"], cache, verify=False)
    store(folder / "results.json", totals)
    seal(folder)


class MonthData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        homes = study.cohort()
        first = {"prompts_sha256": study.intentions.PROMPTS_SHA256, "fixture": True}
        for p in (
            patch.object(study, "cohort", return_value=[homes[0], homes[-1]]),
            patch.object(study, "GGUF", (MODEL,)),
            patch.object(study, "DRAWS", 40),
            patch.object(study.intentions, "plan", return_value=first),
            patch.object(study.intentions, "GGUF", ()),
        ):
            p.start()
            cls.addClassCleanup(p.stop)
        readings = {
            (lang, text, order): ("unclear" if order == "rotate" else study.cautious(text))
            for lang, voices in study.scripted().items()
            for style in voices.values()
            for text in style.values()
            for order in study.ORDERS
        }
        cls.cache = {MODEL: (None, readings)}
        fixture(cls.root, cls.cache)
        cls.data = month.build(cls.root)

    def copy(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return copytree(self.root, Path(tmp.name) / "sample")

    def decode(self, run):
        return [
            dict(zip(self.data["fields"], self.data["days"][i], strict=True))
            for i in self.data["paths"][run["path"]]
        ]

    def test_public_fields_order_names_and_day_counts(self):
        data = self.data
        self.assertEqual(data, json.loads(encode(data)))
        self.assertEqual(encode(data), encode(month.build(str(self.root))))
        self.assertEqual(len(data["paths"]), len(set(map(tuple, data["paths"]))))
        self.assertEqual(len(data["days"]), len(set(map(encode, data["days"]))))
        homes = {h["home"]: h for h in data["homes"]}
        keys = {}
        for row in read_log(self.root / "carryover" / "paths.jsonl.gz", limit=month.LIMIT):
            home, lang = homes[row["home"]], row["language"]
            people = study.household(row["home"])["members"]
            self.assertEqual(home["names"], [[p["name_en"], p["name"]] for p in people])
            agenda = schedule(row["home"], 30)
            self.assertEqual(home["tasks"], [[d.task["task_en"], d.task["task"]] for d in agenda])
            self.assertEqual(home["owners"], [d.owner for d in agenda])
            runs = home["runs"][lang]
            self.assertEqual(runs["rules"]["path"], runs[f"{MODEL}/original"]["path"])
            self.assertEqual(set(runs), set(data["arms"]))
            for label, run in runs.items():
                source = row["runs"][label]
                path = row["paths"][source["path"]]
                days = self.decode(run)
                self.assertEqual(len(days), 30)
                self.assertEqual(run["reads"], len(source["readings"]["replies"]))
                self.assertEqual(sum(d["reply_reads"] for d in days), run["reads"])
                self.assertFalse(any(d["reply_reads"] for d in days[7:]))
                for index, (day, raw, turn) in enumerate(
                    zip(days, path["days"], path["trace"]["turns"], strict=True)
                ):
                    for name in ("case", "who", "need", "accepted_minutes"):
                        self.assertEqual(day[name], raw[name])
                    for name in (
                        "served",
                        "clean",
                        "agreed_clean",
                        "denied",
                        "asks",
                        "actions",
                        "excess_shares",
                    ):
                        self.assertEqual(day[name], raw["counts"][name])
                    for name in ("contacts", "burden"):
                        self.assertEqual(day[name], [raw[name][p] for p in month.MEMBERS])
                    self.assertEqual(day["eligible"], [int(p in raw["eligible"]) for p in month.MEMBERS])
                    actions = encode(turn["actions"])
                    self.assertEqual(keys.setdefault(actions, day["action_id"]), day["action_id"])
                    agreement = month.compact(row["home"], index + 1, people, lang)
                    self.assertEqual(day["agreement"], agreement["kind"])
                    self.assertEqual(home["lighter"][index], agreement["lighter"])
        self.assertEqual(len(set(keys.values())), len(keys))
        for key in ("trace", "choice", "detail", "reason", "private_replies", "correct"):
            self.assertNotIn(f'"{key}":'.encode(), encode(data))

    def test_first_week_counts_match_live_reader(self):
        class Count:
            def __init__(self, agent):
                self.agent = agent
                self.reads = [0] * study.DAYS

            def act(self, obs):
                start = len(self.agent.readings["replies"])
                action = self.agent.act(obs)
                self.reads[obs["day"] - 1] += len(self.agent.readings["replies"]) - start
                return action

        home = self.data["homes"][0]
        for label in ("rules", MODEL + "/rotate"):
            agent = study._Reader(label, "zh", self.cache)
            counter = Count(agent)
            record(home["home"], 30, counter, language="zh", bank=study.scripted())
            self.assertEqual(
                [d["reply_reads"] for d in self.decode(home["runs"]["zh"][label])], counter.reads
            )
            self.assertEqual(sum(counter.reads), len(agent.finish()["replies"]))

    def test_withdrawal_precedes_a_reply_due_in_the_same_minute(self):
        seed = self.data["homes"][0]["home"]
        day = next(d for d in schedule(seed, 30) if d.case == "withdraw")
        offer = month.Invitation(day.key, day.task["service"], *day.interval)
        who = day.candidates[0]
        profile = next(p for p in study.household(seed)["members"] if p["id"] == who)
        for offset, expected in ((0, 1), (-1, 2)):
            ask_at = month.REVIEW - profile["delay"] + offset
            moves = [
                {"op": "wait", "minutes": ask_at},
                {"op": "ask", "who": who},
                {"op": "wait", "minutes": month.REVIEW - ask_at},
                {"op": "end"},
            ]
            people = {who: month.Resident(profile)}
            self.assertEqual(month._invitations(people, day, offer, moves), expected)

    def test_primary_and_windows_reconstruct_from_displayed_data(self):
        data = self.data
        for window, (start, stop) in data["windows"].items():
            tallies = {
                "different_person": 0,
                "different_eligible": 0,
                "different_burden": 0,
                "different_actions": 0,
            }
            affected = set()
            for home in data["homes"]:
                for runs in home["runs"].values():
                    baseline = self.decode(runs["rules"])
                    self.assertEqual(self.decode(runs["first"])[7:], baseline[7:])
                    for order in data["orders"]:
                        compared = self.decode(runs[f"{MODEL}/{order}"])
                        for day in range(start - 1, stop):
                            a, b = compared[day], baseline[day]
                            if a["served"] and b["served"] and a["who"] != b["who"]:
                                tallies["different_person"] += 1
                                affected.add(home["home"])
                            for tag in ("eligible", "burden", "actions"):
                                key = "action_id" if tag == "actions" else tag
                                tallies["different_" + tag] += a[key] != b[key]
            for k, value in tallies.items():
                self.assertEqual(value, data["totals"][MODEL][window]["pair"][k])
                self.assertEqual(
                    value, sum(split[MODEL][window]["pair"][k] for split in data["by_split"].values())
                )
            if window == "follow":
                primary = data["primary"][MODEL]
                self.assertGreater(primary["different_person"], 0)
                self.assertEqual(primary["different_person"], tallies["different_person"])
                self.assertEqual(primary["days"], 2 * 4 * 23)
                self.assertEqual(primary["any_difference"], len(affected))
                self.assertEqual(
                    primary["percent"], round(100 * tallies["different_person"] / primary["days"], 6)
                )

    def test_plan_manifest_and_upstream_binding(self):
        folder = self.copy()
        (folder / "carryover" / "plan.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "plan.json"):
            month.build(folder)
        folder = self.copy()
        (folder / "carryover" / "results.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "manifest.json"):
            month.build(folder)
        folder = self.copy()
        (folder / "intentions" / "manifest.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "sources.json"):
            month.build(folder)
        folder = self.copy()
        (folder / "intentions" / "results.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "manifest.json"):
            month.build(folder)

    def test_resealed_rows_cannot_override_calendars_or_windows(self):
        for name, message, change in (
            ("paths", "language", lambda rows: rows.reverse()),
            ("paths", "prior work", lambda rows: rows[0]["paths"][0]["days"][1]["burden"].update(m0=500)),
            ("paths", "reply readings", lambda rows: rows[0]["runs"]["rules"]["readings"]["replies"].pop()),
            (
                "homes",
                "windows",
                lambda rows: rows[0]["cells"][MODEL][0]["windows"]["follow"]["pair"].clear(),
            ),
        ):
            with self.subTest(message=message):
                root = self.copy()
                change_log(root, name + ".jsonl.gz", change)
                with self.assertRaisesRegex(ValueError, message):
                    month.build(root)
        root = self.copy()
        folder = root / "carryover"
        report = folder / "results.json"
        altered = json.loads(report.read_bytes())
        altered["primary"][MODEL]["interval"][0] = -1
        report.write_bytes(json_bytes(altered))
        seal(folder)
        with self.assertRaisesRegex(ValueError, "results.json"):
            month.build(root)
