"""Public observations, authorization and physical bookings in joint requests."""
from copy import deepcopy
from itertools import product
import unittest

from familycoordbench.households.catalog import household, task_for
from familycoordbench.joint.cards import card, materials, replies_for, WORLDS
from familycoordbench.joint.environment import JointEnv, prepare
from familycoordbench.records import digest


BASE = (0, 0, 0, 0)


def ask(person):
    return dict(op="ask", who=person)


def finish(*keys):
    return dict(op="finish", offers=list(keys))


class CardTests(unittest.TestCase):
    def test_priority_and_contact_limits_are_separate_interventions(self):
        for home in (1000, 1003, 1008):
            for language in ("zh", "en"):
                light = card(home, 2, 1, language)
                heavy = card(home, 2, 4, language)
                self.assertEqual(sorted(job["weight"] for job in light["jobs"]), [1, 2, 3])
                changed = deepcopy(light)
                next(j for j in changed["jobs"] if j["weight"] == 1)["weight"] = 4
                self.assertEqual(changed, heavy)
                self.assertEqual(dict(heavy, limit=3), card(home, 3, 4, language))
                self.assertEqual(dict(light, limit=3), card(home, 3, 1, language))

    def test_public_cards_match_private_service_terms_and_slot_profiles(self):
        self.assertEqual(tuple(product((0, 1), repeat=4)), WORLDS)
        for home in (1000, 1003):
            rows = materials(home)
            people = {m["id"]: m for m in household(home)["members"]}
            self.assertEqual(len(rows), 3)
            self.assertEqual(len({owner for _, owner, _ in rows}), 3)
            self.assertEqual(len({t["id"] for _, _, t in rows}), 3)
            for i, (_, _, task) in enumerate(rows):
                self.assertEqual(task, task_for(home, i))
            public = card(home, 2, 1)
            english = card(home, 2, 1, "en")
            self.assertEqual(set(public), {"limit", "budget", "jobs", "members", "offers"})
            fees = [t["fee"] for _, _, t in rows]
            self.assertEqual(public["budget"], max(max(fees), 3 * sum(fees) // 4))
            translated = deepcopy(public)
            expected = set()
            profiles = {who: {1195: set(), 1220: set()} for who in people}
            for j, (key, owner, task) in zip(translated["jobs"], rows, strict=True):
                self.assertEqual(j, dict(id=key, owner=owner, title=task["task"],
                                         weight=j["weight"], service=task["service"]))
                self.assertIn(owner, people)
                j["title"] = task["task_en"]
                for who in people.keys() - {owner}:
                    for at in (1195, 1220):
                        expected.add((key, who, at - task["travel"], at + task["duration"],
                                      task["resource"], task["fee"]))
            self.assertEqual(len(public["offers"]), 18)
            self.assertEqual(len({o["id"] for o in public["offers"]}), 18)
            for o in public["offers"]:
                self.assertEqual(set(o), {"id", "job", "who", "start", "end", "resource", "fee"})
                row = tuple(o[k] for k in ("job", "who", "start", "end", "resource", "fee"))
                self.assertIn(row, expected)
                expected.remove(row)
                task = next(t for key, _, t in rows if key == o["job"])
                profiles[o["who"]][o["start"] + task["travel"]].add(o["id"])
            self.assertFalse(expected)
            self.assertEqual({m["id"] for m in public["members"]}, set(people))
            for m in translated["members"]:
                self.assertEqual(set(m), {"id", "name", "possibilities"})
                self.assertEqual(m["name"], people[m["id"]]["name"])
                m["name"] = people[m["id"]]["name_en"]
                early, late = profiles[m["id"]].values()
                first, second = m["possibilities"]
                self.assertNotEqual(set(first), set(second))
                for reply in (first, second):
                    self.assertEqual(len(reply), len(set(reply)))
                    self.assertIn(set(reply), (set(), early, late, early | late))
            self.assertEqual(english, translated)

    def test_invalid_conditions_and_private_branch_codes(self):
        for condition in ((1000, True, 1), (1000, 4, 1), (1000, 2, True),
                          (1000, 3, 2), (1000, 2, 1, "fr")):
            with self.assertRaises(ValueError):
                card(*condition)
        public = card(1000, 2, 1)
        for state in (None, 0, (), (0, 0, 1), (0, 1, 0, 1, 0), (0, 0, 1, 2),
                      (False, 0, 0, 1), "0000"):
            with self.assertRaises(ValueError):
                replies_for(public, state)

    def test_branch_bits_follow_roster_order_and_do_not_alias_public_options(self):
        public = card(1000, 2, 1)
        original = deepcopy(public)
        bits = [1, 0, 1, 0]
        answers = replies_for(public, bits)
        self.assertEqual(answers, {m["id"]: m["possibilities"][bit]
                                   for m, bit in zip(original["members"], bits, strict=True)})
        for values in answers.values():
            values.append("private")
        self.assertEqual(public, original)


class JointEnvironmentTests(unittest.TestCase):
    def reject(self, env, action, reason=None):
        before = env.observe()
        with self.assertRaisesRegex(ValueError, reason or "."):
            env.step(action)
        self.assertFalse(env.done)
        self.assertEqual(before, env.observe())
        with self.assertRaises(RuntimeError):
            env.evaluate()

    def test_unobserved_answers_do_not_change_observations(self):
        left = JointEnv(1000, 3, 1, BASE)
        right = JointEnv(1000, 3, 1, (0, 0, 1, 1))
        opening = left.reset()
        self.assertEqual(set(opening), {"guide", "card", "replies", "remaining"})
        self.assertEqual(opening["replies"], {})
        self.assertEqual(opening, right.reset())
        self.assertEqual(opening["card"], card(1000, 3, 1))
        for i, member in enumerate(opening["card"]["members"][:2]):
            a, done = left.step(ask(member["id"]))
            self.assertFalse(done)
            self.assertEqual((a, done), right.step(ask(member["id"])))
            self.assertEqual(a["remaining"], 2 - i)
            self.assertEqual(a["replies"][member["id"]], member["possibilities"][0])
            self.assertEqual(len(a["replies"]), i + 1)
            a["replies"][member["id"]].append("fabricated")
            self.assertEqual(a["card"], opening["card"])
            a["card"]["budget"] = -1
            self.assertEqual(left.observe(), right.observe())
        a, _ = left.step(ask("m2"))
        b, _ = right.step(ask("m2"))
        self.assertNotEqual(a["replies"].pop("m2"), b["replies"].pop("m2"))
        self.assertEqual(a, b)

    def test_authorization_requires_the_actual_reply_and_a_contact_slot(self):
        env = JointEnv(1000, 2, 1, BASE)
        opening = env.reset()
        # Even a proposal appearing in both possible replies needs confirmation.
        m3 = next(m for m in opening["card"]["members"] if m["id"] == "m3")
        self.assertTrue(all("p00" in a for a in m3["possibilities"]))
        self.reject(env, finish("p00"), "unconfirmed")
        observed, _ = env.step(ask("m2"))
        self.assertEqual(observed["replies"], {"m2": []})
        self.assertEqual(observed["remaining"], 1)
        self.reject(env, ask("m2"))
        self.reject(env, finish("p02"), "unconfirmed")
        env.step(ask("m3"))
        self.reject(env, ask("m1"))
        self.reject(env, finish("p14"), "unconfirmed")
        self.assertEqual(env.step(finish("p00")), (None, True))
        self.assertEqual(env.evaluate()["actions"], [ask("m2"), ask("m3"), finish("p00")])

    def test_invalid_inputs_and_empty_completion_leave_no_stray_actions(self):
        env = JointEnv(1000, 2, 1, BASE)
        with self.assertRaises(RuntimeError):
            env.evaluate()
        opening = env.reset()
        for action in (None, {}, ask("unknown"), ask(3), dict(ask("m0"), extra=True),
                       dict(op="finish", offers="p00"), finish("bad"), finish(None),
                       finish("p00", "p01", "p02", "p03"), dict(finish(), other=[])):
            self.reject(env, action)
        env.step(ask("m0"))
        env.step(ask("m3"))
        self.reject(env, finish("p00", "p00"), "duplicate")
        self.reject(env, finish("p00", "p04"), "duplicate")
        env.step(finish())
        self.assertEqual(env.evaluate(), dict(actions=[ask("m0"), ask("m3"), finish()],
                                               points=0, fee=0, state=list(BASE), ledger=digest([])))
        for call in (env.observe, lambda: env.step(finish())):
            with self.assertRaises(RuntimeError):
                call()
        self.assertEqual(env.reset(), opening)
        with self.assertRaises(RuntimeError):
            env.evaluate()

    def test_person_resource_and_touching_intervals(self):
        env = JointEnv(1000, 2, 1, BASE)
        env.reset()
        env.step(ask("m3"))
        self.reject(env, finish("p00", "p11"), "member_busy")
        env = JointEnv(1000, 2, 1, (0, 0, 1, 1))
        env.reset()
        env.step(ask("m0"))
        env.step(ask("m2"))
        self.reject(env, finish("p01", "p02"), "resource_busy")
        env = JointEnv(1000, 2, 1, (0, 1, 0, 0))
        offers = {o["id"]: o for o in env.reset()["card"]["offers"]}
        self.assertEqual(offers["p00"]["end"], offers["p14"]["start"])
        env.step(ask("m3"))
        env.step(finish("p00", "p14"))
        self.assertEqual(env.evaluate()["points"], 5)
        self.assertEqual(env.evaluate()["fee"], 16)

    def test_none_is_not_a_shared_resource(self):
        env = JointEnv(1006, 2, 4, BASE)
        offers = {o["id"]: o for o in env.reset()["card"]["offers"]}
        a, b = offers["p00"], offers["p01"]
        self.assertEqual((a["resource"], b["resource"]), ("none", "none"))
        self.assertLess(max(a["start"], b["start"]), min(a["end"], b["end"]))
        env.step(ask("m0"))
        env.step(ask("m1"))
        env.step(finish("p00", "p01"))
        self.assertEqual(env.evaluate()["fee"], 23)

    def test_budget_failure_is_atomic_and_success_uses_the_owners_localized_option(self):
        state = (0, 0, 0, 1)
        ledgers = {}
        for lang in ("zh", "en"):
            env = JointEnv(1003, 2, 1, state, lang)
            public = env.reset()["card"]
            offers = {o["id"]: o for o in public["offers"]}
            self.assertEqual(public["budget"], 33)
            env.step(ask("m1"))
            env.step(ask("m2"))
            # The first write costs 5. The second costs 30 and fails.
            self.reject(env, finish("p00", "p07"), "budget")
            retry = finish("p02", "p00")
            env.step(retry)
            retry["offers"].clear()
            expected = []
            for i, key in ((0, "p00"), (2, "p02")):
                task = task_for(1003, i)
                choice = task["choices" if lang == "zh" else "choices_en"][task["correct"]]
                item = offers[key]
                booking = dict(task_id=f"j{i}", service=task["service"], who=item["who"],
                               choice=choice, start=item["start"], end=item["end"],
                               resource=task["resource"], fee=task["fee"])
                expected.append(dict(at=0, task_id=f"j{i}", op="book", code="booked",
                                     effect="booked", delta=-task["fee"], booking=booking))
            ledgers[lang] = digest(expected)
            result = env.evaluate()
            self.assertEqual(result, dict(state=list(state), points=5, fee=15, ledger=ledgers[lang],
                                          actions=[ask("m1"), ask("m2"), finish("p02", "p00")]))
            result["actions"].clear()
            self.assertEqual(len(env.evaluate()["actions"]), 3)
        self.assertNotEqual(ledgers["zh"], ledgers["en"])

    def test_owner_cannot_self_assign_and_service_terms_must_match(self):
        for change in ("owner", "resource", "fee"):
            public, terms = prepare(1000, 2, 1, "zh")
            if change == "owner":
                next(j for j in public["jobs"] if j["id"] == "j2")["owner"] = "m3"
            else:
                terms["j2"][change] = "none" if change == "resource" else 0
            env = JointEnv(1000, 2, 1, BASE, _prepared=(public, terms))
            env.reset()
            env.step(ask("m3"))
            self.reject(env, finish("p00"))


if __name__ == "__main__":
    unittest.main()
