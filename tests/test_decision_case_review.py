import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from collections import OrderedDict
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import decision_case_review as reviews
from combination_preview import decision_page


class CaseReviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / 'analysis').mkdir()
        source = ROOT / 'examples/sync_fifo/analysis/decision-table-preview.json'
        shutil.copyfile(source, root / 'analysis/decision-table-preview.json')
        table = json.loads(source.read_text(encoding='utf8'))
        refs = {a for r in table['rules'] for v in r['expectations'].values() for a in v['sourceAnchorRefs']}
        refs.update(a for r in table['rules'] for a in r['sourceAnchorRefs'])
        self.anchor = next(iter(refs))
        self.model = SimpleNamespace(root=root, profile='default', snapshot_id='snap',
            resolved=refs, records={a: dict(kind='Anchor', artifact='SPEC') for a in refs},
            anchor_spans={a: dict(startLine=1) for a in refs},
            preview_link_lock=Lock(), preview_link_index=({}, {}, OrderedDict()))
        self.page = decision_page(self.model, 0, 1)
        self.row = self.page['rows'][0]

    def body(self):
        return dict(snapshotId='snap', previewDigest=self.page['previewDigest'], draftRevision=0,
            selections=self.row['selections'], revision=0, applicability='excluded',
            reachability='unknown', stimulusLegality='forbidden', anchorRefs=[self.anchor],
            reviewer='engineer', reason='Specification reviewed')

    def test_review_is_scoped_and_exclusion_is_explicit(self):
        result = reviews.submit(self.model, self.body())
        self.assertEqual(result['revision'], 1)
        page = decision_page(self.model, 0, 1)
        self.assertEqual(page['rows'][0]['applicability'], 'excluded')
        self.assertEqual(page['rows'][0]['reachability'], 'unknown')
        self.assertNotEqual(page['reviewDigest'], self.page['reviewDigest'])
        gaps = decision_page(self.model, 0, 1, gaps_only=True)
        self.assertNotIn(self.row['id'], [r['id'] for r in gaps['rows']])
        with self.assertRaises(reviews.CaseReviewConflict):
            reviews.submit(self.model, self.body())
        self.model.snapshot_id = 'new'
        self.assertEqual(decision_page(self.model, 0, 1)['rows'][0]['applicability'], 'unknown')

    def test_missing_basis_invalid_selection_and_stale_digest(self):
        for change in (dict(anchorRefs=[]), dict(anchorRefs=['missing']),
                       dict(selections={}), dict(reviewer=' '), dict(previewDigest='old')):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    reviews.submit(self.model, dict(self.body(), **change))

    def test_forbidden_and_unreachable_do_not_exclude_a_case(self):
        reviews.submit(self.model, dict(self.body(), applicability='applicable', reachability='unreachable'))
        page = decision_page(self.model, 0, 1, gaps_only=True)
        self.assertIn(self.row['id'], [row['id'] for row in page['rows']])


    def test_evaluation_digest_tracks_review_and_snapshot(self):
        original = self.row['evaluationDigest']
        self.assertEqual(original, decision_page(self.model, 0, 1)['rows'][0]['evaluationDigest'])
        reviews.submit(self.model, dict(self.body(), applicability='applicable'))
        updated = decision_page(self.model, 0, 1)['rows'][0]
        self.assertEqual(updated['id'], self.row['id'])
        self.assertNotEqual(updated['evaluationDigest'], original)
        self.model.snapshot_id = 'new'
        self.assertNotEqual(decision_page(self.model, 0, 1)['rows'][0]['evaluationDigest'], original)


if __name__ == '__main__':
    unittest.main()
