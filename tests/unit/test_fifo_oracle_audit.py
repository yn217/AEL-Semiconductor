"""Exercise the specification-only FIFO audit with isolated fault fixtures."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fifo_oracle_audit as audit
import run_fifo_decisions as runner


class FifoOracleAuditTest(unittest.TestCase):
    def test_spec_only_evidence_is_attached_to_review_request(self):
        result = audit.audit()
        self.assertTrue(result['passed'])
        self.assertEqual(len(result['rows']), 24)
        self.assertEqual(result['humanReview'], 'unverified')
        packet = runner.review_packet(dict(oracleSha256=result['oracleSha256'],
                                          oracleLfSha256=result['oracleSha256'], rtlLfSha256='0' * 64,
                                          tool='not run', oracleAudit=result))
        self.assertEqual(packet['mechanicalAudit']['specSha256'], result['specSha256'])
        self.assertTrue(all(row['specLine'] > 0 and row['reviewState'] == 'unreviewed'
                            for row in packet['rows']))

    def test_wrong_oracle_is_reported_without_rtl(self):
        with tempfile.TemporaryDirectory() as tmp:
            oracle = Path(tmp) / 'oracle.json'
            document = json.loads(audit.ORACLE.read_text(encoding='utf8'))
            document['rows'][0]['expected']['wr_accept'] = 1
            oracle.write_text(json.dumps(document), encoding='utf8')
            result = audit.audit(oracle=oracle)
            self.assertFalse(result['passed'])
            self.assertEqual([r['id'] for r in result['rows'] if not r['passed']], [document['rows'][0]['id']])

    def test_specification_changes_are_checked_and_unknown_prose_stops(self):
        text = audit.SPEC.read_text(encoding='utf8')
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / 'fifo.md'
            changed = text.replace('|0|1|1|1|0|1|', '|0|1|1|0|0|1|', 1)
            self.assertNotEqual(text, changed)
            spec.write_text(changed, encoding='utf8')
            self.assertFalse(audit.audit(spec=spec)['passed'])
            spec.write_text(text.replace('reset中wr_accept/rd_accept=0', 'reset behavior changed'), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'changed specification prose'):
                audit.audit(spec=spec)

    def test_missing_and_duplicate_oracle_rows_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            oracle = Path(tmp) / 'oracle.json'
            document = json.loads(audit.ORACLE.read_text(encoding='utf8'))
            document['rows'].append(document['rows'][0])
            oracle.write_text(json.dumps(document), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'duplicate oracle row'):
                audit.audit(oracle=oracle)
            document['rows'] = document['rows'][1:-1]
            oracle.write_text(json.dumps(document), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'complete specification table'):
                audit.audit(oracle=oracle)

    def test_stale_audit_cannot_be_used_for_review_packet(self):
        result = audit.audit()
        result['specSha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'changed since the mechanical audit'):
            runner.review_packet(dict(oracleAudit=result, oracleSha256=result['oracleSha256']))

    def test_oracle_disagreement_stops_before_simulator(self):
        from unittest.mock import patch
        failure = dict(passed=False, rows=[dict(id='ROW-1', passed=False)])
        with patch.object(audit, 'audit', return_value=failure), patch.object(runner.subprocess, 'run') as execute:
            with self.assertRaisesRegex(ValueError, 'differs from written specification: ROW-1'):
                runner.run('verilator', 'make')
            execute.assert_not_called()


if __name__ == '__main__':
    unittest.main()
