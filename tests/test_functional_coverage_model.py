import copy
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import coverage_report as cr


def sample():
    return {
        "definitions": [{"id": "D1", "covergroupRef": "cg", "coverpointRefs": ["cp"], "crossRefs": [],
                         "sampleEvent": "posedge clk", "options": {}, "sourceAnchors": []}],
        "bins": [{"id": "B1", "parentRef": "cp", "kind": "normal", "rangeSpec": "0:3", "wildcard": False,
                  "atLeast": 1, "weight": 1, "sourceAnchors": []},
                 {"id": "B2", "parentRef": "cp", "kind": "ignore", "rangeSpec": "4", "wildcard": False,
                  "atLeast": 1, "weight": 1, "sourceAnchors": []}],
        "measurements": [{"runId": "r1", "definitionDigest": "x", "instanceRef": "i", "binRef": "B1",
                          "hitCount": 0, "status": "measured", "toolMetricRefs": []},
                         {"runId": "r1", "definitionDigest": "x", "instanceRef": "i", "binRef": "B2",
                          "hitCount": None, "status": "not_collected", "toolMetricRefs": []}],
    }


class FunctionalCoverageModelTest(unittest.TestCase):
    def test_ambiguous_coverpoint_and_cross_ownership_rejected(self):
        d = sample()
        d['definitions'][0]['crossRefs'] = ['cp']
        self.assertTrue(any('ambiguous coverage parentRef' in e for e in cr.check_functional_coverage(d)))
        d = sample()
        d['definitions'].append(dict(d['definitions'][0], id='D2'))
        self.assertTrue(any('ambiguous coverage parentRef' in e for e in cr.check_functional_coverage(d)))

    def test_valid_payload(self):
        self.assertEqual(cr.check_functional_coverage(sample()), [])

    def test_transition_spec_and_iff_ref_valid(self):
        d = sample()
        d["definitions"][0]["iffRef"] = "en"
        d["bins"][0]["transitionSpec"] = "0=>1=>2"
        self.assertEqual(cr.check_functional_coverage(d), [])
        d["bins"][0]["transitionSpec"] = None
        self.assertTrue(cr.check_functional_coverage(d))
        d = sample(); d["definitions"][0]["iffRef"] = ""
        self.assertTrue(cr.check_functional_coverage(d))

    def test_kinds_and_statuses(self):
        for kind in ("normal", "ignore", "illegal"):
            d = sample(); d["bins"][0]["kind"] = kind
            self.assertEqual(cr.check_functional_coverage(d), [])
        d = sample(); d["bins"][0]["kind"] = "default"
        self.assertTrue(cr.check_functional_coverage(d))
        d = sample(); d["measurements"][1]["status"] = "skipped"
        self.assertTrue(cr.check_functional_coverage(d))

    def test_null_vs_zero(self):
        d = sample()
        self.assertEqual(cr.measurement_state(d["measurements"][0])["state"], "zero_hit")
        self.assertEqual(cr.measurement_state(d["measurements"][0])["hitCount"], 0)
        state = cr.measurement_state(d["measurements"][1])
        self.assertEqual((state["state"], state["hitCount"]), ("not_collected", None))

    def test_measured_requires_count_and_others_forbid_it(self):
        d = sample(); d["measurements"][0]["hitCount"] = None
        self.assertTrue(cr.check_functional_coverage(d))
        d = sample(); del d["measurements"][0]["hitCount"]
        self.assertTrue(cr.check_functional_coverage(d))
        d = sample(); d["measurements"][1]["hitCount"] = 0
        self.assertTrue(cr.check_functional_coverage(d))
        d = sample(); d["measurements"][0]["hitCount"] = -1
        self.assertTrue(cr.check_functional_coverage(d))
        self.assertEqual(cr.measurement_state({"status": "measured", "hitCount": None})["state"], "unknown")
        self.assertEqual(cr.measurement_state({"status": "unsupported"})["state"], "unsupported")
        self.assertEqual(cr.measurement_state({"status": "bogus"})["state"], "unknown")

    def test_references_and_duplicates(self):
        d = sample(); d["bins"][0]["parentRef"] = "nope"
        self.assertTrue(any("parentRef" in e for e in cr.check_functional_coverage(d)))
        d = sample(); d["measurements"][0]["binRef"] = "nope"
        self.assertTrue(any("binRef" in e for e in cr.check_functional_coverage(d)))
        d = sample(); d["measurements"].append(copy.deepcopy(d["measurements"][0]))
        self.assertTrue(any("duplicate measurement" in e for e in cr.check_functional_coverage(d)))
        d = sample(); d["bins"].append(copy.deepcopy(d["bins"][0]))
        self.assertTrue(any("duplicate bin" in e for e in cr.check_functional_coverage(d)))

    def test_missing_required_and_unknown_fields(self):
        d = sample(); del d["definitions"][0]["sampleEvent"]
        self.assertTrue(cr.check_functional_coverage(d))
        d = sample(); d["bins"][0]["extra"] = 1
        self.assertTrue(cr.check_functional_coverage(d))
        d = sample(); d["bins"][0]["atLeast"] = 0
        self.assertTrue(cr.check_functional_coverage(d))

    def test_digest_mismatch_is_unknown_not_reused(self):
        d = sample()
        current = cr.functional_coverage_digest(d)
        m = dict(d["measurements"][0], definitionDigest=current)
        self.assertEqual(cr.measurement_state(m, current)["state"], "zero_hit")
        self.assertEqual(cr.measurement_state(d["measurements"][0], current),
                         {"state": "unknown", "hitCount": None, "reason": "definition_digest_mismatch"})
        d["bins"][0]["rangeSpec"] = "0:7"
        self.assertNotEqual(cr.functional_coverage_digest(d), current)


if __name__ == "__main__":
    unittest.main()
