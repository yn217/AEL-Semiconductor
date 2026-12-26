import copy
import json
import unittest

from tools.audit_fifo_oracle import SPEC, ORACLE, audit


class OracleAuditTest(unittest.TestCase):
    def test_spec_table_and_mutated_expectation(self):
        spec = SPEC.read_text(encoding="utf8")
        oracle = json.loads(ORACLE.read_text(encoding="utf8"))
        self.assertTrue(audit(spec, oracle)["passed"])
        changed = copy.deepcopy(oracle)
        changed["rows"][-1]["expected"]["wr_accept"] = 1
        result = audit(spec, changed)
        self.assertFalse(result["passed"])
        self.assertEqual(len(result["errors"]), 1)
        changed["rows"].pop()
        self.assertFalse(audit(spec, changed)["passed"])
