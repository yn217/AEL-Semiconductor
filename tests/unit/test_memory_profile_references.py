import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import memory_model as model
from unit.test_memory_contract_model import memory, port, rule


class MemoryProfileReferenceTests(unittest.TestCase):
    def test_port_reference_must_cover_every_source_profile(self):
        source = memory(profiles=["p1", "p2"])
        a = port("P-A", profiles=["p1", "p2"])
        b = port("P-B", profiles=["p1"])
        findings = model.check_model([source, a, b])
        self.assertTrue(any(f["code"] == "PROFILE_MISMATCH" and f.get("ref") == "P-B" for f in findings))
        b["profiles"].append("p2")
        self.assertEqual(model.check_model([source, a, b]), [])

    def test_collision_rule_requires_port_in_each_selected_profile(self):
        source = rule(profiles=["p1", "p2"])
        findings = model.check_model([port("P-A", profiles=["p1", "p2"]), port("P-B"), source])
        self.assertTrue(any(f["code"] == "PROFILE_MISMATCH" and f.get("ref") == "P-B" for f in findings))
