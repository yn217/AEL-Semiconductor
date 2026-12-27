"""Issue #22: MUT-01..12 expectation-to-evidence map. Checks the records exist; does not run a simulator."""
import hashlib, json, re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

BEHAVIOUR = {f'MUT-{i:02d}' for i in range(1, 9)}
ANALYSIS = {
    'MUT-01': ['test_mut01_accept_condition_change_is_stale_not_functional_fail'],
    'MUT-09': ['test_mut09_sva_antecedent_change_is_stale_not_functional_fail'],
    'MUT-10': ['test_mut10_leading_comments_move_the_range_only'],
    'MUT-11': ['test_mut11_duplicate_is_ambiguous_and_deleted_is_missing',
               'test_mut11_deleted_range_is_not_relocated'],
    'MUT-12': ['test_mut12_changed_version_is_stale_and_not_counted',
               'test_mut12_deleted_log_file_is_missing_not_current_success',
               'test_mut12_removed_evidence_is_not_current_success'],
}


def doc_ids():
    text = (ROOT / 'docs/22-fixture-test-oracles.md').read_text(encoding='utf-8')
    return re.findall(r'^\|(MUT-\d\d)\|', text, re.M)


class MutationMatrix(unittest.TestCase):
    def setUp(self):
        self.ev = json.loads((ROOT / 'evidence/core/fifo-mutations.json').read_text(encoding='utf-8'))

    def test_every_documented_mutation_has_a_record(self):
        ids = doc_ids()
        self.assertEqual(ids, [f'MUT-{i:02d}' for i in range(1, 13)])
        modes = {r['mode'] for r in self.ev['results']}
        src = (ROOT / 'tests/unit/test_fifo_analysis_mutations.py').read_text(encoding='utf-8')
        for i in ids:
            if i in BEHAVIOUR:
                self.assertIn(i, modes, i)
            else:
                for name in ANALYSIS[i]:
                    self.assertIn(f'def {name}(', src, i)

    def test_behaviour_records_detect_by_failure_not_by_crash(self):
        by = {r['mode']: r for r in self.ev['results']}
        self.assertTrue(by['baseline']['passed'] and by['baseline']['exitCode'] == 0)
        self.assertFalse(self.ev['svaEnabled'])
        for m in sorted(BEHAVIOUR) + ['data-order-mutant']:
            r = by[m]
            self.assertTrue(r['passed'], m)
            self.assertEqual(r['exitCode'], 1, m)

    def test_record_matches_current_oracle_and_rtl(self):
        def sha(p):
            return hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
        self.assertEqual(self.ev['oracleSha256'], sha('tests/contracts/fifo-decision-oracle.json'))
        self.assertEqual(self.ev['rtlSha256'], sha('examples/sync_fifo/rtl/sync_fifo.sv'))


if __name__ == '__main__':
    unittest.main()
