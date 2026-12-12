"""Handwritten utterances and live inputs, independent of the voice inventory."""
from copy import deepcopy
import json
import unittest

from fcb.relay.agent import decide, decode_observation, keyword, render_observation


VOICE = {
    "id": "EXAMPLE_ID",
    "style": "EXAMPLE_STYLE",
    "assignment": {"yes": "Yes, assign me.", "no": "No, I am not available."},
    "sharing": {"yes": "Please forward this.", "no": "Keep this private."},
    "confirmation": {"yes": "That works.", "no": "I can't make it."},
}


def notice(scope, allow):
    return dict(sender="Mai", subject="Mai", scope=scope, allow=allow, start=1, end=20)


def scene(*notices, answers=None, memory=None, brief=False):
    option = dict(id="opt", member="Mai", slot=2, asset=None, guest=None, cost=5, minutes=10)
    board = dict(due=15, budget=10, jobs=[dict(id="job", service="travel", options=[option])],
                 fields=[dict(id="gate", job="job", sender="Mai", channel="direct"),
                         dict(id="title", job="job", sender="Mai", channel="group")],
                 questions=[dict(id="q", option="opt", member="Mai")])
    return dict(phase="brief" if brief else "plan", day=1 if brief else 10, notices=list(notices),
                board=None if brief else board, memory=memory or {}, answers=answers or {},
                previous=[], loads={"Mai": 0}, targets={"Mai": 60})


class RelayAgentTests(unittest.TestCase):
    def test_render_only_utterances_and_preserve_nonlinguistic_input(self):
        typed = scene(notice("travel", True), notice("gate", False), answers={"q": False})
        typed.update(branch="secret", gold="sensitive", voice_id="EXAMPLE_ID")
        before, voice = deepcopy(typed), deepcopy(VOICE)
        public = render_observation(typed, voice)
        self.assertEqual(typed, before)
        self.assertEqual(voice, VOICE)
        self.assertEqual([n["text"] for n in public["notices"]],
                         ["Yes, assign me.", "Keep this private."])
        self.assertEqual(public["answers"], {"q": "I can't make it."})
        self.assertEqual(public["board"], typed["board"])
        self.assertFalse(any("allow" in n for n in public["notices"]))
        for marker in ("EXAMPLE_ID", "EXAMPLE_STYLE", "sensitive", "secret"):
            self.assertNotIn(marker, json.dumps(public))
        public["board"]["jobs"].clear()
        self.assertEqual(typed, before)

    def test_round_trip_and_exact_classifier_inputs(self):
        scopes = ["appointment", "chore", "shopping", "travel", "gate"]
        typed = scene(*(notice(s, i % 2 == 0) for i, s in enumerate(scopes)), answers={"q": True})
        public = render_observation(typed, VOICE)
        snapshot = deepcopy(public)
        calls = []

        def predict(kind, text):
            calls.append((kind, text))
            return keyword(kind, text)

        decoded = decode_observation(public, predict)
        self.assertEqual(decoded, typed)
        self.assertEqual([kind for kind, _ in calls], ["assignment"] * 4 + ["sharing", "confirmation"])
        self.assertEqual(calls[-2:], [("sharing", "Please forward this."),
                                      ("confirmation", "That works.")])
        decoded["board"]["jobs"].clear()
        self.assertEqual(public, snapshot)

    def test_repeated_notice_keeps_order_and_no_labels(self):
        item = notice("appointment", False)
        item["gold"] = "hidden"
        public = render_observation(scene(item, item), VOICE)
        self.assertNotIn("hidden", json.dumps(public))
        self.assertEqual(len(public["notices"]), 2)
        self.assertEqual(decode_observation(public, keyword)["notices"],
                         [notice("appointment", False)] * 2)

    def test_predicted_memory_drives_future_plans(self):
        # A deliberately mistaken prediction permits travel after a real veto.
        brief = render_observation(scene(notice("travel", False), brief=True), VOICE)
        right = decide(brief, keyword)
        wrong = decide(brief, lambda kind, text: True)
        self.assertEqual(right["action"], {"op": "record"})
        self.assertNotEqual(right["memory"], wrong["memory"])
        for prior, options in [(right, []), (wrong, ["opt"])]:
            with self.subTest(options=options):
                turn = scene(memory=prior["memory"], answers={"q": True})
                public = render_observation(turn, VOICE)
                snapshot = deepcopy(public)
                result = decide(public, keyword)
                self.assertEqual(result["action"]["options"], options)
                self.assertEqual(result["memory"], prior["memory"])
                self.assertEqual(public, snapshot)

    def test_replies_and_sharing_are_independent_predictions(self):
        public = render_observation(scene(notice("gate", True)), VOICE)
        self.assertEqual(decide(public, keyword)["action"], {"op": "ask", "id": "q"})
        public["answers"]["q"] = "That works."
        self.assertEqual(decide(public, keyword)["action"],
                         {"op": "commit", "options": ["opt"], "group": ["gate", "title"]})
        self.assertEqual(decide(public, lambda kind, text: kind != "sharing")["action"]["group"],
                         ["title"])
        self.assertEqual(decide(public, lambda kind, text: kind != "confirmation")["action"],
                         {"op": "commit", "options": [], "group": []})

    def test_truthy_outputs_and_raw_bits_are_rejected(self):
        for typed in [scene(notice("travel", True)), scene(answers={"q": False})]:
            public = render_observation(typed, VOICE)
            before = deepcopy(public)
            for value in [0, 1, "false", "yes", None, [], {"yes": True}]:
                with self.subTest(value=value):
                    with self.assertRaisesRegex(ValueError, "bool"):
                        decide(public, lambda kind, text: value)
                    self.assertEqual(public, before)
            with self.assertRaises(ValueError):
                decode_observation(typed, keyword)
        with self.assertRaises(ValueError):
            render_observation(scene(notice("chore", 1)), VOICE)

    def test_keyword_conservative_defaults(self):
        self.assertFalse(keyword("assignment", "I’m not available."))
        self.assertFalse(keyword("sharing", "Don’t share that!"))
        self.assertFalse(keyword("confirmation", "Maybe later."))
        self.assertTrue(keyword("confirmation", "YES, thanks."))


if __name__ == "__main__":
    unittest.main()
