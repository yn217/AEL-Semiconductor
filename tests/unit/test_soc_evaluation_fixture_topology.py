"""Structural checks for the docs/99 §8.1 topology proposal."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from model_loader import check_soc_evaluation_fixture
from soc_evaluation_fixture import propose_topology


class TopologyContract(unittest.TestCase):
    def setUp(self):
        self.candidate = propose_topology()["candidate"]

    def test_proposal_is_valid_and_remains_unexecuted(self):
        self.assertEqual(check_soc_evaluation_fixture(self.candidate), [])
        self.assertEqual(self.candidate["executionStatus"], "not_implemented")
        self.assertEqual(propose_topology("MVP")["status"], "not_required")
        self.assertEqual(propose_topology("M3")["status"], "not_required")

    def test_missing_base_fixture_is_rejected(self):
        self.candidate["fixtures"] = [f for f in self.candidate["fixtures"] if f["id"] != "sync_fifo"]
        self.assertIn("missing fixture sync_fifo", check_soc_evaluation_fixture(self.candidate))

    def test_duplicate_and_self_connections_are_rejected(self):
        connection = self.candidate["connections"][0]
        self.candidate["connections"].extend([copy.deepcopy(connection), {"from": "u_host", "to": "u_host"}])
        errors = check_soc_evaluation_fixture(self.candidate)
        self.assertTrue(any("duplicate connection" in e for e in errors))
        self.assertTrue(any("itself" in e for e in errors))

    def test_orphan_bridge_and_direct_protocol_connection_are_rejected(self):
        self.candidate["connections"] = [{"from": "u_arb", "to": "u_noc"}]
        errors = check_soc_evaluation_fixture(self.candidate)
        self.assertTrue(any("explicit bridge" in e for e in errors))
        self.assertTrue(any("has no connection" in e for e in errors))

    def test_bridge_cannot_be_used_in_reverse_direction(self):
        self.candidate['connections'][0] = {'from': 'u_noc', 'to': 'u_arb', 'viaBridge': 'br_arb_noc'}
        self.assertTrue(any('does not match endpoints' in e
                            for e in check_soc_evaluation_fixture(self.candidate)))


if __name__ == "__main__":
    unittest.main()
