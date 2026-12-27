import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..")
sys.path.insert(0, ROOT)
import high_order_exploration as h

RECORD_PATH = os.path.join(ROOT, "tests", "contracts", "high-order-exploration-record.json")


def load_committed():
    with open(RECORD_PATH, encoding="utf-8") as f:
        return json.load(f)


class HighOrderRecordTests(unittest.TestCase):
    def test_sample_record_matches_committed_record(self):
        self.assertEqual(h.sample_record(), load_committed())

    def test_committed_record_is_canonical_json(self):
        with open(RECORD_PATH, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(text, json.dumps(load_committed(), indent=2, sort_keys=True) + "\n")

    def test_evidence_class_separates_design_reference_product_and_acceptance(self):
        ec = h.sample_record()["evidenceClass"]
        self.assertTrue(ec["designProposal"])
        self.assertTrue(ec["referenceImplementation"])
        self.assertFalse(ec["product"])
        self.assertFalse(ec["independentAcceptance"])
        self.assertIn("section 9", ec["basis"])

    def test_record_is_not_evaluated_or_approved(self):
        rec = h.sample_record()
        self.assertFalse(rec["evaluated"])
        self.assertFalse(rec["approved"])
        self.assertIn("independent_acceptance", rec["unsupported"])

    def test_repro_command_reproduces_committed_record(self):
        out = subprocess.run([sys.executable, "high_order_exploration.py"], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), load_committed())

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            h.build_record("s", ["a", "a"], "ordered_k", 4, 6)
        with self.assertRaises(ValueError):
            h.build_record("s", ["a", "b"], "simultaneous_k", 3, 6)
        with self.assertRaises(ValueError):
            h.build_record("s", ["a", "b"], "simultaneous_k", 7, 6)
        with self.assertRaises(ValueError):
            h.build_record("s", ["a", "b"], "bogus", 4, 6)
        with self.assertRaises(ValueError):
            h.build_record("s", ["a", "b"], "simultaneous_k", 4, 6, {"o1": []})


if __name__ == "__main__":
    unittest.main()
