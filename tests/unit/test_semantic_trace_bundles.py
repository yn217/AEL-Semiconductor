import unittest

from semantic_trace_bundles import evaluate_bundle


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.context = dict(snapshotId='S', profileId='P', indexDigest='D')
        self.atoms = {a: dict(self.context, atomId=a, role=r)
                      for a, r in [('A', 'condition'), ('B', 'state_update'), ('C', 'output')]}
        self.fragments = {f: dict(self.context, fragmentId=f, artifactId='RTL', originalSpans=[
            dict(snapshotId='S', artifactId='RTL', byteStart=1, byteEnd=4)])
                          for f in ('F1', 'F2', 'F3')}
        self.candidates = {c: dict(self.context, candidateId=c, atomId=a, role=self.atoms[a]['role'],
                                   fragmentIds=[f], contradictions=[])
                           for c, a, f in [('X', 'A', 'F1'), ('Y', 'B', 'F2'), ('Z', 'C', 'F3')]}
        self.alternatives = [[dict(atomId='A', role='condition'), dict(atomId='B', role='state_update')],
                             [dict(atomId='C', role='output')]]

    def evaluate(self, ids):
        return evaluate_bundle(self.context, self.alternatives, ids, self.candidates, self.fragments, self.atoms)

    def test_each_bundle_and_alternative_is_evaluated_independently(self):
        partial = self.evaluate(['X'])
        self.assertFalse(partial['complete'])
        self.assertEqual(partial['alternatives'][0]['missing'], [dict(atomId='B', role='state_update')])
        self.assertTrue(self.evaluate(['X', 'Y'])['complete'])
        self.assertTrue(self.evaluate(['Z'])['complete'])
        self.assertEqual(self.evaluate(['X', 'Y'])['functionalStatus'], 'not_evaluated')
        self.assertEqual(self.evaluate(['X', 'Y'])['reviewState'], 'candidate')

    def test_stale_conflicting_and_unresolved_candidates_do_not_cover_roles(self):
        self.fragments['F2']['snapshotId'] = 'old'
        self.candidates['Z']['contradictions'] = ['reset mismatch']
        result = self.evaluate(['X', 'Y', 'Z', 'missing'])
        self.assertFalse(result['complete'])
        self.assertEqual([r['reason'] for r in result['rejected']],
                         ['missing_or_stale_fragment', 'contradiction', 'missing_or_stale_candidate'])
        with self.assertRaises(ValueError):
            self.evaluate(['X', 'X'])
