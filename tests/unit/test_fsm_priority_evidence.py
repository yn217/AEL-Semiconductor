import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from unit.test_fsm_contract_model import good, transition
from model_loader import check_fsm_candidates


class FsmPriorityEvidenceTests(unittest.TestCase):
    def test_unanchored_priority_never_resolves_outgoing_order(self):
        records = good()
        records[3] = transition("T-START", "S-IDLE", "S-RUN", 0)
        records[4] = transition("T-RESET", "S-IDLE", "S-IDLE", 1)
        records[4]["priorityAnchors"] = []
        summary, diagnostics = check_fsm_candidates(records)
        self.assertEqual(summary["FSM-A"]["outgoingPriority"]["S-IDLE"], "unknown")
        self.assertIn("FSM-PRI", [d[0] for d in diagnostics])
        records[4]["priorityAnchors"] = ["ANC-2"]
        summary, diagnostics = check_fsm_candidates(records)
        self.assertEqual(summary["FSM-A"]["outgoingPriority"]["S-IDLE"], "defined")
        self.assertEqual(diagnostics, [])
