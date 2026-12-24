import copy
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import interaction_drafts as drafts
from interaction_preview import interaction_page


class InteractionDraftTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        (root / 'analysis').mkdir()
        self.source = root / 'analysis/interaction-preview.json'
        shutil.copyfile(ROOT / 'examples/sync_fifo/analysis/interaction-preview.json', self.source)
        table = json.loads(self.source.read_text(encoding='utf8'))
        anchors = {a for case in table['cases'] for e in case['expectations'] for a in e['sourceAnchorRefs']}
        self.model = SimpleNamespace(root=root, profile='default', snapshot_id='snap', resolved=anchors,
                                     records={a: {'kind': 'Anchor'} for a in anchors})

    def test_save_preview_conflict_and_rebase(self):
        original = self.source.read_bytes()
        context = drafts.load(self.model)
        table = copy.deepcopy(context['table'])
        table['title'] = 'Edited'
        args = dict(snapshot='snap', digest=context['baseDigest'], revision=0, table=table, reason='Review')
        self.assertEqual(drafts.save(self.model, **args)['revision'], 1)
        self.assertEqual(self.source.read_bytes(), original)
        page = interaction_page(self.model, matrix=(0, 0, 'same_edge'), draft_revision=1)
        self.assertEqual(page['title'], 'Edited')
        with self.assertRaises(drafts.InteractionDraftConflict):
            drafts.save(self.model, **args)
        self.source.write_bytes(original + b'\n')
        current = drafts.load(self.model)
        self.assertTrue(current['stale'])
        with self.assertRaises(drafts.InteractionDraftConflict):
            interaction_page(self.model, matrix=(0, 0, 'same_edge'), draft_revision=1)
        args.update(digest=current['currentBaseDigest'], revision=1)
        with self.assertRaises(drafts.InteractionDraftConflict):
            drafts.save(self.model, **args)
        self.assertEqual(drafts.save(self.model, **args, rebase=True)['revision'], 2)

    def test_invalid_temporal_reference_is_rejected(self):
        context = drafts.load(self.model)
        table = copy.deepcopy(context['table'])
        table['cases'][0]['occurrences'][0]['stepRef'] = 'MISSING'
        with self.assertRaises(ValueError):
            drafts.validate(self.model, table, context['table'])


if __name__ == '__main__':
    unittest.main()
