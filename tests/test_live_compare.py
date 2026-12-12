from copy import deepcopy
import unittest

from fcb.live.compare import contrast, outcomes
from fcb.live.engine import simulate
from fcb.live.policies import joint, omit_latest


class MatchedTests(unittest.TestCase):
    def test_shared_prefix_does_not_inflate_households(self):
        def generate(fn):
            return [simulate(fn, seed=i, days=30, branch=b, policy_name=fn.__name__)
                    for i in (2, 4) for b in ("base", "prior_veto")]
        left, right = generate(omit_latest), generate(joint)
        report = contrast(outcomes(left), outcomes(reversed(right)))
        self.assertEqual(report["questions_per_episode"]["delta"], 0.5)
        self.assertEqual(report["pass_rate"]["delta"], -0.5)
        self.assertEqual(report["pass_rate"]["negative"], 2)
        self.assertEqual(report["pass_rate"]["households"], 2)
        self.assertIsNone(contrast(outcomes(left[:2]), outcomes(right[:2]))["pass_rate"]["ci95"])
        with self.assertRaises(ValueError):
            outcomes(left + left)
        with self.assertRaises(ValueError):
            contrast(outcomes(left[1:]), outcomes(right))
        altered = deepcopy(left)
        altered[-1]["world_hash"] = "different"
        with self.assertRaises(ValueError):
            contrast(outcomes(altered), outcomes(right))
