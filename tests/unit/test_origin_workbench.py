import unittest

from origin_workbench import OriginStore, prove


class OriginWorkbenchTest(unittest.TestCase):
    def test_proof_and_revoked_premise(self):
        p, q = dict(symbol='p'), dict(symbol='q')
        self.assertEqual(prove([p], q)['status'], 'SAT')
        self.assertEqual(prove([p, dict(op='not', arg=p)], q)['premiseStatus'], 'UNSAT')
        store = OriginStore()
        self.addCleanup(store.db.close)
        binding = dict(O=dict(locatorRef='L', revisionId='R', text='write accepted'))
        evidence = [dict(occurrenceId='O', locatorRef='L', revisionId='R', quote='write accepted')]
        common = dict(scope=dict(ip='FIFO', profile='default', revisionId='S'), sourceEvidence=evidence)
        explicit = dict(common, candidateId='A', origin='EXPLICIT', statement='write accepted', formula=p)
        store.save('C', 1, explicit, 'candidate', 'author', 'source', binding)
        store.review('C', 1, 'A', 'APPROVED', 'reviewer', 'checked',
                     dict(sourceEntails=True, scopeConfirmed=True))
        derived = dict(common, candidateId='B', origin='DERIVED', statement='derived',
                       premises=['A'], formula=dict(op='or', args=[p, q]), derivation=dict(expression='p or q'))
        result = store.save('C', 1, derived, 'candidate', 'author', 'derive', binding)
        self.assertEqual(result['derivation']['status'], 'UNSAT')
        store.review('C', 1, 'B', 'APPROVED', 'reviewer', 'checked', dict(formulaReviewed=True))
        self.assertEqual(store.use_check('B', store.latest('C', 1), 'obligation'), [])
        store.review('C', 1, 'A', 'REJECTED', 'reviewer', 'source ambiguity')
        self.assertIn('premise_unapproved', store.use_check('B', store.latest('C', 1), 'obligation'))

    def test_gap_requires_confirmed_search(self):
        store = OriginStore()
        self.addCleanup(store.db.close)
        finding = dict(findingId='G', kind='GAP_CANDIDATE', question='What happens on reset?',
                       sourceEvidence=[], searchedScopes=['FIFO chapter'], unresolvedReferences=[],
                       alternativeInterpretations=[], relatedRequirementRefs=[])
        store.save('C', 1, finding, 'finding', 'author', 'question', {})
        store.transition('C', 1, 'G', 'SEARCHING', 'reviewer', 'search')
        with self.assertRaises(ValueError):
            store.transition('C', 1, 'G', 'CONFIRMED_GAP', 'reviewer', 'no results')
        result = store.transition('C', 1, 'G', 'CONFIRMED_GAP', 'reviewer', 'checked',
                                  dict(reviewer='reviewer', scopesConfirmed=True))
        self.assertEqual(result['resolutionState'], 'CONFIRMED_GAP')
