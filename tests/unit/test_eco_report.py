"""ECO candidate view: impact IDs, retest targets, and unrelated evidence."""
import shutil, sys, tempfile, unittest
from types import SimpleNamespace
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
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

    def models(self):
        """Two synthetic snapshots: ART-A changes; ART-B and its chain do not."""
        def records():
            return {
                'ART-A': dict(kind='Artifact'), 'ART-B': dict(kind='Artifact'),
                'ANC-A': dict(kind='Anchor', artifact='ART-A'),
                'ANC-B': dict(kind='Anchor', artifact='ART-B'),
                'REQ-A': dict(kind='Requirement', sourceAnchors=['ANC-A']),
                'REQ-B': dict(kind='Requirement', sourceAnchors=['ANC-B']),
                'VP-A': dict(kind='VerificationPattern', requirements=['REQ-A']),
                'VP-B': dict(kind='VerificationPattern', requirements=['REQ-B']),
                'EV-A': dict(kind='EvidenceRun', results=[dict(patternId='VP-A', checkpointId='CP-01', status='pass')]),
                'EV-B': dict(kind='EvidenceRun', results=[dict(patternId='VP-B', checkpointId='CP-01', status='pass')]),
            }
        def model(snapshot, hash_a, recs):
            digests = {k: 'd-' + k for k in recs}
            sources = {k: SimpleNamespace(hash=hash_a if k == 'ART-A' else 'h-' + k) for k in ('ART-A', 'ART-B')}
            return SimpleNamespace(root='/p', profile='default', snapshot_id=snapshot, records=recs,
                                   record_digests=digests, sources=sources, resolved=set(), runs={})
        return model('S1', 'old', records()), model('S2', 'new', records())

    def test_unrelated_evidence_not_retested(self):
        base, cur = self.models()
        rep = change_impact.eco_report(base, cur)
        self.assertEqual(rep['changedIds'], ['ART-A'])
        impacted = {r['id'] for r in rep['impacted']}
        retest = {r['id'] for r in rep['unverified']}
        self.assertTrue({'EV-A', 'VP-A'} <= retest)
        self.assertIn(dict(unresolvedId='VP-A', reason='unmapped_pattern', profileId='default'),
                      rep['retestPreview'])
        self.assertEqual(rep['unrelatedEvidenceIds'], ['EV-B'])
        for unrelated in ('EV-B', 'VP-B', 'REQ-B', 'ANC-B', 'ART-B'):
            self.assertNotIn(unrelated, impacted)
            self.assertNotIn(unrelated, retest)
        self.assertEqual(rep['approval'], 'not_applied')
        self.assertEqual(rep['unaffectedClaim'], 'not_established')

    def test_changed_evidence_run_is_retested_not_unrelated(self):
        base, cur = self.models()
        cur.records['EV-B'] = dict(cur.records['EV-B'], note='edited')
        cur.record_digests['EV-B'] = 'd-EV-B-changed'
        rep = change_impact.eco_report(base, cur)
        self.assertIn('EV-B', rep['changedIds'])
        self.assertIn('EV-B', {r['id'] for r in rep['unverified']})
        self.assertEqual(rep['unrelatedEvidenceIds'], [])

    def test_post_eco_run_not_unverified_and_deleted_pattern_undetermined(self):
        base, cur = self.models()
        cur.records['EV-NEW'] = dict(kind='EvidenceRun', results=[dict(patternId='VP-B', checkpointId='CP-01', status='pass')])
        cur.record_digests['EV-NEW'] = 'd-EV-NEW'
        del cur.records['VP-A']
        del cur.record_digests['VP-A']
        rep = change_impact.eco_report(base, cur)
        self.assertIn('EV-NEW', rep['postEcoRunIds'])
        self.assertNotIn('EV-NEW', {r['id'] for r in rep['unverified']})
        self.assertIn('VP-A', {r['id'] for r in rep['undetermined']})

    def test_same_snapshot_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, base = self.load(tmp)
            with self.assertRaises(ValueError):
                change_impact.eco_report(base, base)

    def test_removed_verification_pattern_is_unverified_and_unresolved(self):
        base, cur = self.models()
        del cur.records['VP-A']
        del cur.record_digests['VP-A']
        rep = change_impact.eco_report(base, cur)
        self.assertIn('VP-A', {r['id'] for r in rep['unverified']})
        row = next(r for r in rep['impacted'] if r['id'] == 'VP-A')
        self.assertEqual(row['requiredAction'], 'retest')
        self.assertIn(dict(unresolvedId='VP-A', reason='removed', profileId='default'), rep['retestPreview'])

    def test_post_eco_pass_run_is_listed_not_unverified(self):
        base, cur = self.models()
        cur.records['EV-NEW'] = dict(kind='EvidenceRun', results=[dict(patternId='VP-A', checkpointId='CP-01', status='pass')])
        cur.record_digests['EV-NEW'] = 'd-EV-NEW'
        rep = change_impact.eco_report(base, cur)
        self.assertIn('EV-NEW', rep['postEcoRunIds'])
        self.assertNotIn('EV-NEW', {r['id'] for r in rep['unverified']})
        self.assertNotIn('EV-NEW', rep['unrelatedEvidenceIds'])
        self.assertIn('EV-A', {r['id'] for r in rep['unverified']})

    def test_unresolved_anchor_is_undetermined(self):
        base, cur = self.models()
        rep = change_impact.eco_report(base, cur)
        row = next(r for r in rep['impacted'] if r['id'] == 'ANC-A')
        self.assertEqual(row['requiredAction'], 'reparse')
        self.assertEqual(row['certainty'], 'undetermined')
        self.assertEqual(row['dependencyKind'], 'source')
        self.assertEqual(row['reasonPath'], ['ART-A', 'ANC-A'])

    def test_impact_rows_carry_stable_scope_digest(self):
        base, cur = self.models()
        first = change_impact.eco_report(base, cur)
        second = change_impact.eco_report(base, cur)
        by_id = {r['id']: r for r in first['impacted']}
        self.assertEqual(by_id['ART-A']['certainty'], 'changed')
        self.assertEqual(len(by_id['ART-A']['scopeDigest']), 64)
        self.assertEqual([r['scopeDigest'] for r in first['impacted']],
                         [r['scopeDigest'] for r in second['impacted']])
        self.assertEqual(first['limits']['notEvaluated'], ['scc', 'blackbox', 'unresolved_hierarchy', 'budget'])

    def test_removed_requirement_with_former_source_is_recorded(self):
        base, cur = self.models()
        base.records['REQ-C'] = dict(kind='Requirement', sourceAnchors=['ANC-A'])
        base.record_digests['REQ-C'] = 'd-REQ-C'
        rep = change_impact.eco_report(base, cur)
        row = next(r for r in rep['impacted'] if r['id'] == 'REQ-C')
        self.assertEqual(row['change'], 'removed')
        self.assertEqual(row['certainty'], 'changed')
        self.assertIn('REQ-C', rep['changedIds'])
        self.assertNotIn('REQ-C', {r['id'] for r in rep['unverified']})

    def test_other_profile_or_project_rejected(self):
        base, cur = self.models()
        cur.profile = 'other'
        with self.assertRaises(ValueError):
            change_impact.eco_report(base, cur)
        base, cur = self.models()
        cur.root = '/other'
        with self.assertRaises(ValueError):
            change_impact.eco_report(base, cur)


if __name__ == '__main__': unittest.main()
