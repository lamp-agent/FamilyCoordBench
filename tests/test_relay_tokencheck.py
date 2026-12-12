"""Token audit tests with byte tokens, no GGUF or native runtime."""
import unittest
from unittest.mock import Mock, call, patch

from fcb.relay import infer, tokencheck
from fcb.relay.protocol import MODELS
from fcb.world import fingerprint


def sample(question, answer, reuse):
    shared = question + "\nMember:"
    prompt = shared + " " + answer
    ids = list(prompt.encode())
    return dict(prompt=prompt, tokens_sha256=fingerprint(ids), label_ids=[65, 66],
                input_tokens=len(ids), reused_tokens=len(shared.encode()) if reuse else 0)


class TokenCheckTests(unittest.TestCase):
    def setUp(self):
        self.rows = [sample("One", "one", False), sample("One", "only", True),
                     sample("Two", "é", False)]
        self.llm = Mock()

        def tokenize(data, *, add_bos, special):
            self.assertFalse(add_bos)
            self.assertTrue(special)
            return list(data)

        self.llm.tokenize.side_effect = tokenize
        backend = patch.object(infer, "load", return_value=(self.llm, None))
        self.load = backend.start()
        self.addCleanup(backend.stop)

    def test_checks_all_models_and_closes_without_eval(self):
        with patch.object(tokencheck, "load_scores", return_value=(self.rows, {})):
            report = tokencheck.verify("evidence")
        self.assertEqual(self.load.call_args_list, [call(m, threads=4) for m in MODELS])
        self.assertEqual(report["trials"], 3 * len(MODELS))
        for model in MODELS:
            self.assertEqual(report["models"][model],
                             dict(trials=3, input_tokens=sum(r["input_tokens"] for r in self.rows),
                                  reused_tokens=len("One\nMember:")))
        self.llm.eval.assert_not_called()
        self.assertEqual(self.llm.close.call_count, len(MODELS))

    def test_each_token_field_checked_and_model_closed_on_error(self):
        for field, bad in (("tokens_sha256", "f"*64), ("label_ids", [66, 65]),
                           ("input_tokens", 123), ("reused_tokens", 0)):
            with self.subTest(field=field):
                rows = [dict(r) for r in self.rows]
                rows[1][field] = bad
                with patch.object(tokencheck, "load_scores", return_value=(rows, {})):
                    with self.assertRaisesRegex(ValueError, f"row 2: {field}"):
                        tokencheck.verify("evidence")
        self.assertEqual(self.llm.close.call_count, 4)
        self.llm.eval.assert_not_called()


if __name__ == "__main__":
    unittest.main()
