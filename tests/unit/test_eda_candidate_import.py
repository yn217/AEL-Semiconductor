import copy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
import model_loader
from sael.integration import cdc_rule_review, eda_candidate_import
from sael.project.project_write_lock import publication_lock
from test_cdc_rule_review import RAW, body_for
from test_sta_cdc_text import setup


class CandidateImportTest(unittest.TestCase):
    def test_replay_rejects_tampering_and_publishes_only_explicit_draft(self):
        with TemporaryDirectory() as tmp:
            root, model, template = setup(tmp, RAW)
            req = next(r for r in model.by_kind['Requirement'] if r['verificationScope'] == 'leaf'
                       and model.profile in r['applicability']['profiles'])
            result = cdc_rule_review.candidate(model, body_for(model, template, req))
            run, summary = result['candidate'], result['summary']
            checked = eda_candidate_import.review(model, run, summary)
            self.assertFalse(checked['written'])
            self.assertFalse((root / '.sael/evidence').exists())
            bad = copy.deepcopy(run)
            bad['edaDiagnostics'][0]['message'] = 'changed'
            with self.assertRaises(ValueError):
                eda_candidate_import.review(model, bad, summary)
            bad_summary = copy.deepcopy(summary)
            bad_summary['reviewRequest']['bindings'][0]['waiver']['state'] = 'none'
            with self.assertRaises(ValueError):
                eda_candidate_import.review(model, run, bad_summary)
            with self.assertRaises(ValueError):
                eda_candidate_import.publish(model, run, summary, '0'*64, 'reviewed')
            with self.assertRaises(ValueError):
                eda_candidate_import.publish(model, run, summary, checked['reviewDigest'], '')
            with publication_lock(root):
                saved = eda_candidate_import.publish(model, run, summary, checked['reviewDigest'], 'Checked crossing')
            self.assertTrue(saved['written'])
            loaded = model_loader.load(root)
            published = loaded.records[run['id']]
            self.assertEqual(published['lifecycle'], 'draft')
            review = published['extensions']['edaCandidateReview']
            self.assertEqual(review['provenance'], summary)
            self.assertFalse(review['approval'])
            self.assertFalse(review['executionVerified'])
            with self.assertRaises(ValueError):
                eda_candidate_import.review(loaded, run, summary)


if __name__ == '__main__':
    unittest.main()
