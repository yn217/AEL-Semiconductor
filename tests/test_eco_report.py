"""ECO candidate view: impact IDs, retest targets, and unrelated evidence."""
import shutil, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import model_loader, change_impact


class EcoReportTests(unittest.TestCase):
    def load(self, tmp):
        project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(tmp) / 'fx',
                                  ignore=shutil.ignore_patterns('.sael-cache'))
        return project, model_loader.load(project)

    def changed(self, tmp):
        project, base = self.load(tmp)
        rtl = project / 'rtl/sync_fifo.sv'
        rtl.write_text(rtl.read_text(encoding='utf8') + '\n// eco\n', encoding='utf8')
        cur = model_loader.load(project, full=True)
        return base, cur

    def test_rtl_change_lists_impact_and_unverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, cur = self.changed(tmp)
            rep = change_impact.eco_report(base, cur)
            self.assertIn('ART-RTL', rep['changedIds'])
            self.assertTrue(rep['unverified'])
            self.assertEqual(rep['approval'], 'not_applied')
            self.assertEqual(rep['unaffectedClaim'], 'not_established')

    def test_unrelated_evidence_not_retested(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, cur = self.changed(tmp)
            rep = change_impact.eco_report(base, cur)
            hit = {r['id'] for r in rep['impacted']}
            self.assertFalse(hit & set(rep['unrelatedEvidenceIds']))
            print('unrelated:', rep['unrelatedEvidenceIds'],
                  'retest:', [r['id'] for r in rep['unverified']])

    def test_same_snapshot_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, base = self.load(tmp)
            with self.assertRaises(ValueError):
                change_impact.eco_report(base, base)


if __name__ == '__main__': unittest.main()
