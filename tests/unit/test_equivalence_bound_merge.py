import copy
import unittest

import verification_equivalence as ve


def signature(a, b):
    return dict(profileId="P", scopeRef="scope", preconditionRefs=[],
                stimulusSequence=[dict(id=a, type="write"), dict(id=b, type="read")],
                temporalRelations=[dict(kind="same_edge", **{"from": a, "to": b})],
                resourceRelations=[], expectedChecks=[dict(id="check", stepRef=b, text="valid")],
                obligationRefs=["O"], semanticVersion="v1")


class BoundMergeTests(unittest.TestCase):
    def test_independent_counterexample_replay_is_not_equivalence(self):
        a, b = signature('a', 'b'), signature('x', 'y')
        replay = ve.replay_counterexample(a, b, {'input': 1}, 's1', lambda sig, w: sig is a)
        self.assertEqual(replay['status'], 'refuted')
        self.assertEqual(replay['leftDigest'], ve.signature_hash(a))
        self.assertEqual(ve.replay_counterexample(a, b, {}, 's1', lambda *_: None)['status'], 'unknown')
        self.assertEqual(ve.replay_counterexample(a, b, {}, 's1', lambda *_: True)['status'], 'not_refuted')

    def test_refutation_and_wrong_checkpoint_block_bound_merge(self):
        sigs = {'A': signature('a', 'b'), 'B': signature('x', 'y')}
        sigs['A']['expectedChecks'].append(dict(id='other', stepRef='a', text='other'))
        p = ve.create_merge_proposal('M', 'A', ['B'],
            [dict(sourceId='B', sourceObligation='O', survivorExpectation='other')],
            profile_id='P', semantic_version='v1')
        bound = ve.bind_merge(p, 's1', sigs)
        self.assertTrue(any('expectation' in x['reason'] for x in bound['unresolved']))
        sigs['A']['expectedChecks'].pop()
        p['obligationMap'][0]['survivorExpectation'] = 'check'
        ref = dict(sourceId='B', snapshotId='s1', profileId='P', signatureDigest='old',
                   witnessRef='counterexample-1', status='cleared')
        bound = ve.bind_merge(p, 's1', sigs, [ref])
        self.assertTrue(any('refutation' in x['reason'] for x in bound['unresolved']))
        with self.assertRaises(ValueError):
            ve.approve(bound, ve.new_catalog(['A', 'B']), dict(kind='human', id='R'), 'P', 'v1',
                       current_snapshot_id='s1', current_signatures=sigs)

    def test_canonical_classification_and_incomplete_signature(self):
        left, right = signature("a", "b"), signature("x", "y")
        right["temporalRelations"][0].update({"from": "y", "to": "x"})
        self.assertEqual(ve.classify(left, right)["classification"], "exact")
        self.assertEqual(ve.signature_hash(left), ve.signature_hash(right))
        right["temporalRelations"][0]["kind"] = "before"
        self.assertNotEqual(ve.classify(left, right)["classification"], "exact")
        del right["semanticVersion"]
        self.assertEqual(ve.classify(left, right)["classification"], "unknown")

    def test_approval_rechecks_inputs_and_preserves_evidence(self):
        sigs = {"A": signature("a", "b"), "B": signature("x", "y")}
        p = ve.create_merge_proposal("M", "A", ["B"],
            [dict(sourceId="B", sourceObligation="O", survivorExpectation="check")],
            old_evidence=[dict(sourceId="B", ref="old-run")], profile_id="P", semantic_version="v1")
        p = ve.bind_merge(p, "s1", sigs)
        catalog = ve.new_catalog(["A", "B"])
        reviewer = dict(kind="human", id="reviewer")
        changed = copy.deepcopy(sigs)
        changed["B"]["expectedChecks"][0]["text"] = "changed"
        with self.assertRaises(ValueError):
            ve.approve(p, catalog, reviewer, "P", "v1", current_snapshot_id="s1", current_signatures=changed)
        updated, _ = ve.approve(p, catalog, reviewer, "P", "v1",
                                current_snapshot_id="s1", current_signatures=sigs)
        self.assertEqual(updated["aliases"]["B"], "A")
        self.assertFalse(updated["legacyEvidence"][0]["migratedToSurvivor"])
        self.assertEqual(catalog["patterns"]["B"]["status"], "active")
