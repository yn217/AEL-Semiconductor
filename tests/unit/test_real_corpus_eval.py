"""Real-data evaluation on the repo's actual spec files; asserts honesty about scale and missing gold."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
import real_corpus_eval as rc
import extraction_eval as ee

SPECS = sorted((ROOT / 'examples').glob('*/specs/*.md'))


class RealCorpus(unittest.TestCase):
    def test_real_specs_measured_and_resume_exact(self):
        self.assertTrue(SPECS)
        r = rc.corpus_report(SPECS)
        print(r['elements'], 'elements', r['estimatedPages'], 'est pages', r['ledger'])
        self.assertGreater(r['elements'], 20)
        self.assertEqual(r['ledger']['problems'], [])
        self.assertEqual(r['ledger']['committed'] + r['ledger']['resubmit'], r['ledger']['total'])

    def test_real_corpus_is_below_500_pages_and_says_so(self):
        r = rc.corpus_report(SPECS)
        self.assertFalse(r['scaleReached'])
        self.assertIn('500-2000 page real spec run', r['notMeasured'])

    def test_empty_corpus_rejected(self):
        with self.assertRaises(ValueError):
            rc.corpus_report([])

    def test_missing_file_rejected(self):
        with self.assertRaises(FileNotFoundError):
            rc.corpus_report([Path(tempfile.gettempdir()) / 'no-such-spec.md'])

    def test_evaluate_rejects_synthetic_gold(self):
        with self.assertRaises(ee.EvalError):
            rc.evaluate_real({'provenance': 'synthetic', 'gold': []}, {'provenance': 'ai-run'})

    def test_evaluate_rejects_non_ai_extraction(self):
        with self.assertRaises(ee.EvalError):
            rc.evaluate_real({'provenance': 'human', 'gold': []}, {'provenance': 'hand-typed'})

    def test_evaluate_accepts_declared_real_inputs(self):
        g = {'provenance': 'human', 'gold': [{'id': 'G1', 'fields': []}]}
        x = {'provenance': 'ai-run', 'extracted': [{'id': 'E1'}], 'matches': [{'extracted': 'E1', 'gold': ['G1']}]}
        self.assertEqual(rc.evaluate_real(g, x)['metrics']['EVAL-001']['value'], 1.0)


if __name__ == '__main__':
    unittest.main()
