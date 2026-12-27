import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from unit.test_ras_contract_model import PROT, FAULT, mod, codes


class RasTargetInstanceTests(unittest.TestCase):
    def test_injection_cannot_borrow_a_protection_from_another_instance(self):
        self.assertEqual(codes([mod(PROT, instancePath=["top", "other"]), FAULT]), ["RAS-INSTANCE-MISMATCH"])
        self.assertEqual(codes([PROT, FAULT]), [])
