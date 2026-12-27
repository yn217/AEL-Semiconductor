import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clock_reset_model as model
from unit.test_clock_reset_domain_model import GOOD


class ClockReferenceBoundaryTests(unittest.TestCase):
    def test_scalar_references_are_not_coerced_from_other_values(self):
        for kind, key in (("ClockDomain", "clockRef"), ("ClockRelation", "a"),
                          ("ClockRelation", "b"), ("ResetDomain", "signalRef")):
            for value in (False, 1, {}, [], " "):
                with self.subTest(kind=kind, key=key, value=value):
                    result = model.load_clock_reset_records([dict(GOOD[kind], **{key: value})], "S1", "default")
                    self.assertEqual(result["records"], [])
                    self.assertEqual(len(result["rejected"]), 1)

    def test_unknown_reference_is_retained_as_unknown(self):
        result = model.load_clock_reset_records([dict(GOOD["ClockDomain"], clockRef="unknown")], "S1", "default")
        self.assertEqual(result["records"][0]["clockRef"], "unknown")
