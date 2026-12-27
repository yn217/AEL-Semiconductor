import copy
import json
import unittest

from tools.audit_fifo_oracle import SPEC, ORACLE, audit


class OracleAuditTest(unittest.TestCase):
    def test_boolean_is_not_an_integer_expectation_or_input(self):
        spec = SPEC.read_text(encoding='utf8')
        oracle = json.loads(ORACLE.read_text(encoding='utf8'))
        for section, field in [('input', 'rst_n'), ('expected', 'wr_accept')]:
            changed = copy.deepcopy(oracle)
            changed['rows'][0][section][field] = False
            self.assertFalse(audit(spec, changed)['passed'])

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
