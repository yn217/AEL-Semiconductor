import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from unit.test_arbitration_contract_model import fixture, check, codes


class FairnessScopeTests(unittest.TestCase):
    def test_fairness_reference_cannot_borrow_another_instance(self):
        records = fixture()
        records[1]["instancePath"] = ["top", "other_arbiter"]
        self.assertEqual(codes(check(records)), ["FAIRNESS_INSTANCE_MISMATCH"])

    def test_matching_instance_resolves_fairness(self):
        self.assertEqual(codes(check(fixture())), [])
