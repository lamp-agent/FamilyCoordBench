from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from familycoordbench.households.catalog import household
from familycoordbench.households.cooperation import plan, probe, process
from familycoordbench.households.people import DAY, Invitation, Resident
from familycoordbench.households.speech import scripted
from familycoordbench.experiments import voices


def member(**kwargs):
    data = dict(household(1000)["members"][0], preference="home", awake=[360, 1260],
                busy=[600, 720], delay=2, capacity=2, style="precise")
    return dict(data, **kwargs)


def request(person, day, at, name, service="home", hour=20):
    start = day * DAY + hour * 60
    due, again = person.ask(Invitation(name, service, start, start+10), at)
    reply, = person.receive(due)
    return reply, again


class ResidentTests(unittest.TestCase):
    def test_consent_is_not_issued_before_reply(self):
        p = Resident(member())
        slot = Invitation("A", "visit", 1200, 1210)
        due, _ = p.ask(slot, 500)
        self.assertFalse(p.commit("A", 501))
        self.assertEqual(p.receive(due)[0].intent, "check")
        self.assertFalse(p.commit("A", due))
        due, repeated = p.ask(slot, due + 1)
        self.assertFalse(repeated)
        self.assertEqual(p.receive(due)[0].intent, "yes")
        self.assertTrue(p.commit("A", due))
        self.assertEqual(p.withdraw("A", due+1).intent, "withdraw")
        self.assertFalse(p.commit("A", due+1))
        self.assertEqual(request(p, 0, due+2, "A", "visit")[0].intent, "withdraw")
        self.assertFalse(p.jobs)

    def test_contact_hours_order_and_release(self):
        p = Resident(member())
        s = Invitation("A", "home", 1200, 1210)
        due, _ = p.ask(s, 610)
        self.assertEqual(due, 722)
        self.assertEqual(p.ask(s, 620), (due, True))
        with self.assertRaises(ValueError):
            p.commit("A", 723)
        reply, = p.receive(724)
        self.assertEqual(reply.at, due)
        self.assertEqual(set(reply.public()), {"at", "member", "task", "text"})
        self.assertTrue(p.commit("A", 724))
        self.assertTrue(p.release("A", 725))
        self.assertFalse(p.release("A", 726))
        self.assertTrue(p.agrees("A"))
        with self.assertRaises(ValueError):
            p.receive(725)
        with self.assertRaises(ValueError):
            p.ask(Invitation("A", "home", 1200, 1211), 726)

    def test_capacity_in_both_time_directions_and_boundary(self):
        p = Resident(member())
        for day in (3, 7):
            r, _ = request(p, day, p.now, str(day))
            self.assertTrue(p.commit(str(day), r.at))
        self.assertEqual(request(p, 1, p.now, "1")[0].intent, "rest")
        self.assertEqual(request(p, 0, p.now, "0")[0].intent, "yes")
        self.assertTrue(p.commit("0", p.now))
        self.assertEqual(p.load(7*DAY + 1200), 2)
        self.assertFalse(p.release("0", 1200))
        self.assertEqual(request(p, 10, p.now, "10")[0].intent, "yes")

    def test_reply_due_at_bedtime_or_busy_period_respects_calendar(self):
        p = Resident(member())
        reply, _ = request(p, 1, 599, "A")
        self.assertEqual(reply.at, 720)
        reply, _ = request(p, 1, 1259, "B")
        self.assertEqual(reply.at, DAY + 360)

    def test_clashes_and_withdrawal_cancel_pending_replies(self):
        p = Resident(member())
        r, _ = request(p, 0, 410, "a")
        self.assertTrue(p.commit("a", r.at))
        self.assertEqual(request(p, 0, r.at, "b")[0].intent, "clash")
        p.ask(p.offers["a"], 500)
        p.withdraw("a", 501)
        self.assertEqual(p.receive(600), [])
        with self.assertRaises(ValueError):
            p.withdraw("a", 605)
        with self.assertRaises(ValueError):
            Invitation("c", "home", 101, 100)

    def test_ambiguous_generated_language_cannot_authorize_anything(self):
        table = scripted()
        table["zh"]["precise"]["check"] = "I promise."
        result = probe(member(), "single", bank=table)
        self.assertEqual(result["replies"][0]["text"], "I promise.")
        self.assertFalse(result["confirmed"])
        table["zh"]["precise"]["yes"] = ""
        self.assertTrue(probe(member(), "clarify", bank=table)["confirmed"])
        self.assertFalse(probe(member(), "pings")["active"])
        self.assertTrue(probe(member(), "pings_no_feedback")["active"])

    def test_cooperation_public_archive(self):
        self.assertEqual(plan()["sha256"]["voices"],
                         "bcf31d9dc5dcecd4443cb7b2e29bc58b48336ffad158ef940adb4e9890d8544b")
        with TemporaryDirectory() as d:
            root = Path(d) / "people"
            data = process(root)
            self.assertEqual((data["all"]["single"], data["all"]["clarify"]), (238, 480))
            self.assertEqual(process(root, verify=True), data)
            with self.assertRaises(FileExistsError):
                process(root)
            (root / "results.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                process(root, verify=True)

    def test_voice_grid_and_replay(self):
        self.assertEqual(len(set(voices.items())), 48)
        self.assertEqual(voices.plan()["prompts_sha256"],
                         "904335bab71b8b201d99ca5bcec149b2455560d580c160a2e562fb0d8adc72d4")
        root = Path(__file__).resolve().parents[1] / "results" / "member-voices"
        for model, stats in voices.finalize(root, verify=True).items():
            self.assertEqual(stats["count"], 48)
            bank, _ = voices.read(root, model)
            for lang in ("en", "zh"):
                for arm in ("single", "pings", "withdraw", "preferred"):
                    a = probe(member(), arm, language=lang)
                    b = probe(member(), arm, language=lang, bank=bank)
                    for row in a["replies"] + b["replies"]:
                        del row["text"]
                    self.assertEqual(a, b)
