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
