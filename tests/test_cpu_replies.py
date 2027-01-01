"""Exercise paired source changes with tiny invented tables and household days."""

from __future__ import annotations

import unittest
from copy import deepcopy
from itertools import product
from types import SimpleNamespace
from unittest.mock import patch

from familycoordbench.analysis import reply_effects as effects
from familycoordbench.experiments import cpu_replies as replay
from familycoordbench.records import digest

TEXTS = ("Please check.", "I can help.", "Not this time.")
MENU = {
    "model": "toy",
    "language": "en",
    "order": "original",
    "readings": {"W": ["check", "decline", "yes"], "L": ["check", "yes", "unclear"]},
    "changed": [1, 2],
}
CELLS = ("WW", "WL", "LW", "LL")


def _path(case, need, hits, served):
    """The first reply is shared. The next text can arrive more than once."""
    actions, replies = [], []

    def act(code, op, **fields):
        actions.append(
            {"minute": len(actions), "action": dict(op=op, **fields), "code": code}
        )

    if need == "service":
        for i, index in enumerate([0] + [1] * hits):
            member = f"m{i}"
            act("invited", "ask", who=member)
            replies.append([i + 1, member, index])
    if served:
        act("booked", "book", who="m1", choice="blue")
        act("notified", "notify", who="m1")
    elif need in ("blocked", "capacity"):
        act("alerted", "alert")
    act("ended", "end")
    complete = int(served or need != "service")
    scores = dict.fromkeys(replay.METRICS + replay.original.METRICS, 0)
    scores.update(
        case=case,
        need=need,
        actions=len(actions),
        served=served,
        complete=complete,
        clean=complete,
        assigned=served,
        asks=len(replies),
        charged=3 * served,
    )
    return {
        "actions": actions,
        "replies": replies,
        "scores": scores,
        "trace_sha256": digest(actions),
        "booking": {"who": "m1", "choice": "blue"} if served else None,
    }


def _day(home, split, wins=(), hits=0, need="service"):
    case = {"blocked": "blocked", "cancelled": "cancel"}.get(need, "steady")
    paths, controls = [], {}
    for cell in CELLS:
        # A positive reading can end the search before the second occurrence.
        seen = min(hits, 1) if cell[1] == "L" else hits
        path = _path(case, need, seen, int(cell in wins))
        if path not in paths:
            paths.append(path)
        table = MENU["readings"][cell[1]]
        controls[cell] = {
            "path": paths.index(path),
            "choices": [0] if cell in wins else [],
            "readings": [[i, table[i]] for _, _, i in path["replies"]],
        }
    # Text 1 is the only differing text read by these households. Replacing
    # text 2 therefore has no effect, including for households that read 1.
    paired = {"WW": "WL", "WL": "WW", "LW": "LL", "LL": "LW"}
    return {
        "home": home,
        "split": split,
        "case": case,
        "need": need,
        "first": digest(home),
        "model": "toy",
        "language": "en",
        "order": "original",
        "paths": paths,
        "controls": controls,
        "replacements": {
            "1": {cell: deepcopy(controls[other]) for cell, other in paired.items()},
            "2": deepcopy(controls),
        },
    }


def _spec(rows):
    return {
        "menus": [deepcopy(MENU)],
        "homes": [{k: row[k] for k in ("home", "split", "case")} for row in rows],
        "baseline_runs": 4 * len(rows),
        "replacement_runs": 8 * len(rows),
        "changed_readings": 2,
        "uncertainty": {"strata": ["dev", "transfer"], "draws": 40, "seed": 73},
    }


class ReplySources(unittest.TestCase):
    def setUp(self):
        self.options = ["blue", "green", "red"]
        key = replay.original._key("en", "task", "detail", self.options, "original")
        self.cache = {}
        for side, choice in (("W", "blue"), ("L", "red")):
            replies = {
                ("en", text, "original"): label
                for text, label in zip(TEXTS, MENU["readings"][side], strict=True)
            }
            self.cache[side] = {"toy": ({key: choice}, replies)}

    def test_compare_decoded_classes_and_reject_an_unknown_class(self):
        self.assertEqual(replay._menu("toy", "en", "original", TEXTS, self.cache), MENU)
        self.cache["L"]["toy"][1]["en", TEXTS[0], "original"] = "A"
        with self.assertRaisesRegex(ValueError, "unknown reply class"):
            replay._menu("toy", "en", "original", TEXTS, self.cache)

    def test_lookup_rejects_a_different_language_order_text_or_unchanged_class(self):
        reader = replay._Readings(
            self.cache["W"]["toy"][1], "en", "original", TEXTS, (0, "check")
        )
        for key in (
            ("zh", TEXTS[0], "original"),
            ("en", TEXTS[0], "rotate"),
            ("en", TEXTS[0] + " ", "original"),
            ("en", TEXTS[0], "original"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                reader[key]
        self.assertEqual(reader.events, [])

    def test_first_letter_selects_tasks_and_second_selects_all_reply_reads(self):
        def record(home, days, agent, *, last, language, bank):
            agent.reader("task", "detail", self.options, language)
            path = _path(last, "service", 2, 0)
            events = []
            for minute, member, index in path["replies"]:
                agent.interpret(TEXTS[index])
                events.append(
                    {
                        "type": "reply",
                        "minute": minute,
                        "member": member,
                        "text": TEXTS[index],
                    }
                )
            day = {"actions": path["actions"], "booking": None, "events": events}
            turn = {
                "first": digest(home),
                "actions": [a["action"] for a in day["actions"]],
            }
            return {"turns": [turn]}, SimpleNamespace(
                agenda=None, evidence=lambda: [day], evaluate=lambda: [path["scores"]]
            )

        with (
            patch.object(replay.original, "GGUF", ("toy",)),
            patch.object(replay.original, "record", record),
            patch.object(replay, "audit") as audit,
        ):
            for cell, swap in product(CELLS, (None, 1, 2)):
                _, path, log, reads = replay._play(
                    {"home": 1, "case": "steady"},
                    MENU,
                    cell,
                    self.cache,
                    TEXTS,
                    {},
                    swap,
                )
                second = "decline" if cell[1] == "W" else "yes"
                if swap == 1:
                    second = "yes" if cell[1] == "W" else "decline"
                self.assertEqual(log["choices"], [0 if cell[0] == "W" else 2])
                self.assertEqual(log["replies"], ["check", second, second])
                self.assertEqual(reads, [[0, "check"], [1, second], [1, second]])
                self.assertEqual([r[2] for r in path["replies"]], [0, 1, 1])
            self.assertEqual(audit.call_count, 12)


class PairedEffects(unittest.TestCase):
    def setUp(self):
        self.rows = [
            _day(1, "dev", ("WL",), hits=1),
            _day(2, "dev", ("WL", "LL"), hits=2),
            _day(3, "transfer", ("WW", "LW"), hits=1),
            _day(4, "transfer", ("LW", "LL")),
            _day(5, "transfer", need="blocked"),
        ]
        self.spec = _spec(self.rows)

    def test_episode_rechecks_both_measured_corners_before_substituting(self):
        day = self.rows[1]
        home = self.spec["homes"][1]

        def play(home, menu, cell, caches, texts, bank, swap):
            cells = day["controls"] if swap is None else day["replacements"][str(swap)]
            run = cells[cell]
            log = {
                "choices": run["choices"],
                "replies": [c for _, c in run["readings"]],
            }
            return day["first"], day["paths"][run["path"]], log, run["readings"]

        key = home["home"], "en"
        archive = {}
        for cell in ("WW", "LL"):
            first, path, log, _ = play(home, MENU, cell, {}, TEXTS, {}, None)
            reference = {
                "first": first,
                "need": day["need"],
                "runs": [{}, dict(log, path=0)],
                "paths": [
                    {
                        "trace_sha256": path["trace_sha256"],
                        "actions": [a["action"] for a in path["actions"]],
                        "scores": {
                            k: path["scores"][k] for k in replay.original.METRICS
                        },
                    }
                ],
            }
            archive[cell] = {key: reference}

        with patch.object(replay, "_play", play):
            self.assertEqual(
                replay._episode(home, MENU, TEXTS, {}, archive, {}, 1), day
            )
            for cell in archive:
                changed = deepcopy(archive)
                changed[cell][key]["runs"][1]["replies"] = []
                with (
                    self.subTest(cell=cell),
                    self.assertRaisesRegex(ValueError, "archived pipeline"),
                ):
                    replay._episode(home, MENU, TEXTS, {}, changed, {}, 1)

    def test_service_denominator_includes_homes_that_never_read_the_target(self):
        summary = effects.Summary(self.spec)
        for row in self.rows:
            summary.add(row)
        report = summary.report()
        self.assertEqual((report["homes"], report["service_homes"]), (5, 4))
        self.assertEqual(
            (report["runs"], report["conditions"], report["changes"]), (60, 5, 2)
        )
        (group,) = report["groups"]
        directions = {
            "WW_LL": (2, 1, 1),
            "WW_LW": (1, 0, 3),
            "WW_WL": (2, 1, 1),
            "LW_LL": (1, 1, 2),
            "WL_LL": (1, 1, 2),
        }
        sources = group["all"]["sources"]
        self.assertEqual(sources.keys(), directions.keys())
        for key, (gains, losses, ties) in directions.items():
            result = sources[key]["service"]
            self.assertEqual(result["homes"], 4)
            self.assertEqual(
                (result["gained"], result["lost"], result["same"]),
                (gains, losses, ties),
            )
            self.assertEqual(result["rate_change"], (gains - losses) / 4)
            self.assertEqual(
                result["after"]["charged"] - result["before"]["charged"],
                3 * (gains - losses),
            )
            self.assertIsNone(result["read_count"])
            self.assertIsNone(result["ci95"])
        self.assertEqual(sources["WW_LL"]["other"]["homes"], 1)
        self.assertEqual(group["dev"]["sources"]["WW_WL"]["service"]["ci95"], [1, 1])

    def test_same_homes_in_an_order_with_no_changes_are_counted_only_once(self):
        rows = [self.rows[3], _day(6, "dev", need="blocked")]
        spec = _spec(rows)
        second = deepcopy(MENU)
        second["order"] = "rotate"
        second["readings"]["L"] = second["readings"]["W"]
        second["changed"] = []
        spec["menus"].append(second)
        spec["baseline_runs"] *= 2
        summary = effects.Summary(spec)
        for row in rows:
            summary.add(row)
        for row in rows:
            summary.add(dict(row, order="rotate", replacements={}))
        report = summary.report()
        self.assertEqual((report["homes"], report["service_homes"]), (2, 1))
        self.assertEqual(
            (report["runs"], report["conditions"], report["changes"]), (32, 4, 2)
        )
        self.assertEqual(report["groups"][1]["all"]["replacements"], {})
        self.assertIsNone(
            report["groups"][1]["dev"]["sources"]["WW_LL"]["service"]["rate_change"]
        )

    def test_swapping_one_text_counts_baseline_reads_and_preserves_task_source(self):
        table = effects._group(self.rows, MENU, None)["replacements"]
        for cell, change, reads in (
            ("WW", 0.25, 4),
            ("WL", -0.25, 3),
            ("LW", 0, 4),
            ("LL", 0, 3),
        ):
            group = table["1"][cell]["service"]
            self.assertEqual(group["rate_change"], change)
            self.assertEqual((group["read_in_homes"], group["read_count"]), (3, reads))
            self.assertEqual(group["changed_actions"], 3 if cell[0] == "W" else 2)
            unseen = table["2"][cell]["service"]
            self.assertEqual(unseen["before"], unseen["after"])
            self.assertEqual(
                (unseen["read_in_homes"], unseen["read_count"], unseen["same"]),
                (0, 0, 4),
            )

    def test_no_service_days_give_no_rate_or_interval(self):
        rows = [
            _day(i, "dev", need=need)
            for i, need in enumerate(("blocked", "capacity", "cancelled"))
        ]
        for row in rows:
            effects._validate(row, MENU)
        pair = effects._effects(rows, "WW", "LL", self.spec["uncertainty"])
        self.assertEqual(pair["service"]["homes"], 0)
        self.assertIsNone(pair["service"]["rate_change"])
        self.assertIsNone(pair["service"]["ci95"])
        self.assertEqual(pair["other"]["homes"], 3)
        self.assertEqual(pair["other"]["before"]["complete"], 3)
        self.assertEqual(pair["other"]["before"]["served"], 0)
        cancelled = rows[-1]
        cancelled["case"] = cancelled["paths"][0]["scores"]["case"] = "stand_down"
        effects._validate(cancelled, MENU)

    def test_unseen_text_cannot_change_even_a_task_choice(self):
        row = self.rows[0]
        row["replacements"]["2"]["WW"]["choices"].append(2)
        with self.assertRaisesRegex(ValueError, "unseen"):
            effects._validate(row, MENU)

    def test_no_divergence_before_the_first_replacement(self):
        for field in ("actions", "member", "arrival", "lookup"):
            row = deepcopy(self.rows[0])
            run = row["replacements"]["1"]["WW"]
            path = deepcopy(row["paths"][run["path"]])
            run["path"] = len(row["paths"])
            row["paths"].append(path)
            if field == "actions":
                path["actions"][1]["action"]["who"] = "m3"
            elif field == "member":
                path["replies"][0][1] = "m3"
            elif field == "arrival":
                path["replies"][1][0] += 1
            else:
                path["replies"][0][2] = 2
                run["readings"][0] = [2, "yes"]
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, "before replacement"),
            ):
                effects._validate(row, MENU)

    def test_each_reading_is_a_prefix_of_arrivals_from_the_correct_source(self):
        row = self.rows[1]
        run = deepcopy(row["controls"]["WW"])
        run["readings"].pop(0)
        with self.assertRaisesRegex(ValueError, "without reply"):
            effects._observed(row, run, MENU, "WW")
        run = deepcopy(row["replacements"]["1"]["WL"])
        run["readings"][-1][1] = "yes"
        with self.assertRaisesRegex(ValueError, "wrong reply source"):
            effects._observed(row, run, MENU, "WL", 1)

    def test_incomplete_combinations_or_household_grid_are_rejected(self):
        for key in (
            ("controls", "LW"),
            ("replacements", "2"),
            ("replacements", "1", "LL"),
        ):
            row = deepcopy(self.rows[0])
            node = row
            for k in key[:-1]:
                node = node[k]
            del node[key[-1]]
            with self.subTest(key=key), self.assertRaises(ValueError):
                effects._validate(row, MENU)
        summary = effects.Summary(self.spec)
        summary.add(self.rows[0])
        with self.assertRaisesRegex(ValueError, "missing conditions"):
            summary.report()
        with self.assertRaisesRegex(ValueError, "unexpected household"):
            summary.add(self.rows[0])

    def test_invalid_delivery_and_need_labels_cannot_shift_the_denominator(self):
        for idx, changes in (
            (0, {"complete": 1}),
            (4, {"served": 1}),
            (0, {"served": True}),
        ):
            row = deepcopy(self.rows[idx])
            row["paths"][0]["scores"].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                effects._validate(row, MENU)
        for need, case in (
            ("other", "steady"),
            ("capacity", "blocked"),
            ("blocked", "cancel"),
            ("blocked", "stand_down"),
            ("cancelled", "steady"),
        ):
            row = _day(1, "dev", need=need)
            row["case"] = row["paths"][0]["scores"]["case"] = case
            with (
                self.subTest(need=need, case=case),
                self.assertRaisesRegex(ValueError, "classification"),
            ):
                effects._validate(row, MENU)
