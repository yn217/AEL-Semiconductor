from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from stimulus_conformance import evaluate

VECTORS = json.loads((ROOT / "tests/contracts/stimulus-conformance-vectors.json").read_text(encoding="utf-8"))


def case(plan_kind, obs_outcome, obs_edge=1, value=1, closed=True):
    p = dict(edge=1, phase="sampled", signal="wr", value=1, domain="clk", instance="f0", kind=plan_kind)
    o = dict(edge=obs_edge, phase="sampled", signal="wr", value=value, domain="clk", instance="f0")
    if obs_outcome:
        o["outcome"] = obs_outcome
    return dict(current=True, windowClosed=closed, plan=[p], observations=[o])


class StimulusConformanceTest(unittest.TestCase):
    def test_shared_vectors(self):
        for c in VECTORS["cases"]:
            with self.subTest(c["id"]):
                self.assertEqual(evaluate(c)["status"], c["expected"])

    def test_present_accept_reject_timeout_distinguished(self):
        self.assertEqual(evaluate(case("present", None))["status"], "matched")
        self.assertEqual(evaluate(case("accept", "accepted"))["status"], "matched")
        self.assertEqual(evaluate(case("accept", None))["status"], "unknown")
        self.assertEqual(evaluate(case("accept", "rejected"))["status"], "mismatch")
        self.assertEqual(evaluate(case("accept", "timeout"))["status"], "unknown")
        self.assertEqual(evaluate(case("present", "rejected"))["status"], "matched")

    def test_explicit_dependency_order_is_checked(self):
        c = case("present", None)
        first = dict(c['plan'][0], id='A', edge=2)
        second = dict(c['plan'][0], id='B', edge=1, dependsOn=['A'])
        c['plan'] = [first, second]
        c['observations'].append(dict(c['observations'][0], edge=2))
        self.assertEqual(evaluate(c)['status'], 'mismatch')
        first['edge'], second['edge'] = 1, 2
        self.assertEqual(evaluate(c)['status'], 'matched')
        second['domain'] = 'other'
        c['observations'].append(dict(c['observations'][0], edge=2, domain='other'))
        self.assertEqual(evaluate(c)['status'], 'unknown')

    def test_out_of_order_stimulus_is_not_matched(self):
        self.assertEqual(evaluate(case("present", None, obs_edge=2))["status"], "unknown")
        c = case("present", None)
        c["plan"].append(dict(c["plan"][0], edge=2))
        c["observations"][0]["edge"] = 2
        c["observations"].append(dict(c["observations"][0], edge=1, value=0))
        self.assertNotEqual(evaluate(c)["status"], "matched")

    def test_conflicting_outcomes(self):
        c = case("accept", "accepted")
        c["observations"].append(dict(c["observations"][0], outcome="rejected"))
        self.assertEqual(evaluate(c)["status"], "conflict")


if __name__ == "__main__":
    unittest.main()

class InvalidCoordinatesTest(unittest.TestCase):
    def test_missing_coordinates_cannot_match_each_other(self):
        c = case("accept", "accepted")
        del c["plan"][0]["domain"]
        del c["observations"][0]["domain"]
        self.assertEqual(evaluate(c)["status"], "error")
        c = case("accept", "accepted")
        del c["observations"][0]["edge"]
        self.assertEqual(evaluate(c)["status"], "unknown")
