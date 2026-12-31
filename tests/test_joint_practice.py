"""Check the offline practice against the service and exact information policies."""
from base64 import b64encode
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from familycoordbench.joint import practice
from familycoordbench.joint.cards import WORLDS, card, replies_for
from familycoordbench.joint.environment import JointEnv, prepare
from familycoordbench.joint.planner import Planner


def choices(packet):
    for home, variants in packet["cases"].items():
        for value, game in variants.items():
            yield int(home), int(value), game


def observed(terms, key):
    return {p["id"]: p["possibilities"][int(bit)] for p, bit in zip(terms["members"], key, strict=True)
            if bit != "-"}


class JointPractice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = practice.render()
        cls.data = json.loads(cls.html.split('id="data">', 1)[1].split("</script>", 1)[0])

    def test_public_profiles_cover_exactly_the_offers_shown(self):
        self.assertEqual(self.data["worlds"], [list(w) for w in WORLDS])
        self.assertEqual(set(self.data["cases"]), {"1009", "1008"})
        for home, value, game in choices(self.data):
            terms = game["public"]
            self.assertEqual(terms["limit"], 2)
            self.assertEqual(terms["budget"], 30 if home == 1009 else 0)
            for lang in ("en", "zh"):
                actual = card(home, 2, value, lang)
                for member, m in zip(terms["members"], actual["members"], strict=True):
                    self.assertEqual(member["name" if lang == "en" else "zh"], m["name"])
                    personal = [o for o in terms["offers"] if o["who"] == m["id"]]
                    for window, answer in zip(member["windows"], m["possibilities"], strict=True):
                        self.assertEqual([o["id"] for o in personal if o["slot"] in window], answer)
                for job, j in zip(terms["jobs"], actual["jobs"], strict=True):
                    self.assertEqual(job["title" if lang == "en" else "zh"], j["title"])
                    self.assertEqual(job["weight"], j["weight"])
                    for o in terms["offers"]:
                        if o["job"] == j["id"]:
                            self.assertEqual(job["slots"][o["slot"]],
                                             [o["start"], o["end"], o["resource"], o["fee"]])

    def test_every_selectable_batch_including_service_conflicts(self):
        errors = set()
        for seed, value, game in choices(self.data):
            terms, service = prepare(seed, 2, value, "en")
            seen = set()
            for key, node in game["nodes"].items():
                state = tuple(1 if bit == "1" else 0 for bit in key)
                env = JointEnv(seed, 2, value, state, "en", _prepared=(terms, service))
                replies = observed(terms, key)
                accepted = sorted(oid for group in replies.values() for oid in group)
                self.assertEqual(node["confirmed"], accepted)
                options = [[None] + [o["id"] for o in terms["offers"]
                                     if o["job"] == j["id"] and o["id"] in accepted]
                           for j in terms["jobs"]]
                for selected in product(*options):
                    ids = sorted(x for x in selected if x)
                    code = ",".join(ids)
                    if code in seen:
                        continue
                    seen.add(code)
                    obs = env.reset()
                    # Reversing the order of contacts cannot change accepted offers or final ledger.
                    for who in reversed(replies):
                        obs, _ = env.step({"op": "ask", "who": who})
                    self.assertEqual(obs["replies"], replies)
                    result = game["deals"][code]
                    try:
                        env.step({"op": "finish", "offers": ids})
                    except ValueError as exc:
                        self.assertEqual(str(exc), "incompatible plan: " + result["error"])
                        errors.add(result["error"])
                    else:
                        actual = env.evaluate()
                        self.assertEqual(result, {k: actual[k] for k in ("points", "fee", "ledger")})
            self.assertEqual(seen, set(game["deals"]))
        self.assertEqual(errors, {"member_busy", "resource_busy", "budget"})

    def test_conditional_hints_use_only_visible_replies(self):
        keys = {"".join(v) for v in product("-01", repeat=4) if v.count("-") >= 2}
        for seed, value, game in choices(self.data):
            terms = card(seed, 2, value, "en")
            plans = {limit: Planner(card(seed, limit, value, "en")) for limit in (2, 3)}
            self.assertEqual(set(game["nodes"]), keys)
            for key, node in game["nodes"].items():
                replies = observed(terms, key)
                best, choice = plans[2].best(replies)
                self.assertEqual(node["best"], ",".join(sorted(choice)))
                self.assertEqual(game["deals"][node["best"]]["points"], best)
                policy = plans[2 if len(replies) < 2 else 3]
                self.assertEqual(node["advice"]["who"], policy.act(replies).get("who"))
                scores = []
                for state in WORLDS:
                    answers = replies_for(terms, state)
                    if any(answers[m] != answer for m, answer in replies.items()):
                        continue
                    known = dict(replies)
                    while (action := policy.act(known))["op"] == "ask":
                        who = action["who"]
                        known[who] = answers[who]
                    scores.append(policy.best(known)[0])
                self.assertEqual(node["advice"]["mean"], sum(scores) / len(scores))

    def test_distinguish_one_round_averages_and_contact_cost(self):
        for seed, value, game in choices(self.data):
            terms = card(seed, 2, value, "en")
            p = Planner(terms)
            self.assertEqual(game["full"], [p.best(replies_for(terms, state))[0] for state in WORLDS])
            self.assertEqual(game["totals"]["adaptive"]["points"], p.expected() * len(WORLDS))
            self.assertEqual(game["totals"]["fixed"]["points"], p.expected("fixed") * len(WORLDS))
            three = Planner(card(seed, 3, value, "en"))
            self.assertEqual(game["totals"]["extra"]["points"], three.expected() * len(WORLDS))
        main = self.data["cases"]["1009"]
        a, b = main["4"]["totals"]["adaptive"], main["4"]["totals"]["extra"]
        self.assertEqual((a["points"], b["points"], a["contacts"], b["contacts"]), (84, 98, 32, 40))
        self.assertNotEqual(main["4"]["nodes"]["----"]["advice"]["who"],
                            main["1"]["nodes"]["----"]["advice"]["who"])

    def test_self_contained_offline_and_cli_check(self):
        self.assertNotIn("https://", self.html)
        self.assertIn('href="../docs/joint.md"', self.html)
        self.assertIn('href="../index.html"', self.html)
        self.assertIn("default-src 'none'", self.html)
        for tag in ("style", "script"):
            code, = re.findall(f"<{tag}>(.*?)</{tag}>", self.html, re.S)
            digest = b64encode(sha256(code.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", self.html)
        with TemporaryDirectory() as tmp, patch.object(practice, "render", return_value=self.html):
            path = Path(tmp) / "trial.html"
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                practice.main(["--out", str(path)])
                practice.main(["--verify", str(path)])
                self.assertEqual(path.read_bytes(), self.html.encode())
                path.write_bytes(b"stale")
                with self.assertRaises(SystemExit):
                    practice.main(["--verify", str(path)])
                self.assertEqual(path.read_bytes(), b"stale")
