from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import implicit_gap as ig
from gap_search_fixture import search_manifest

SRC = ("REQ-MSHR-003", "REQ-MSHR-005", "REQ-MSHR-006")


def probe(obs="respond_list"):
    return dict(targetKey="MSHR", scopeDigest="s1", caseRef="merge+refill", observableRef=obs,
                phase="same_edge", viewpoint="優先", requiredSourceRefs=list(SRC), assumptionRefs=[])


def rule(id, expected="include", kind="direct", applies=True, obs="respond_list", approved=True, **kw):
    return dict(dict(id=id, observableRef=obs, phase="same_edge", origin="requirement", kind=kind,
                targetKey='MSHR', scopeDigest='s1', caseRef='merge+refill', viewpoint='優先', sourceRef=SRC[0],
                applies=applies, approved=approved, expected=expected, sourceAnchorRef="A-" + id), **kw)


class ImplicitGapTest(unittest.TestCase):
    def cls(self, rules, inspected=SRC, p=None):
        p = p or probe()
        return ig.classify(p, rules, search_manifest(inspected, rules, p['scopeDigest']), "v1")

    def test_scope_and_missing_basis_do_not_define_an_expectation(self):
        unrelated = dict(rule("other"), caseRef="different-case")
        missing = self.cls([unrelated])
        self.assertEqual(missing["classification"], "missing_candidate")
        self.assertTrue(missing["candidateId"].startswith("GFC-"))
        self.assertEqual(missing["candidateId"], self.cls([unrelated])["candidateId"])
        ungrounded = dict(rule("bad"), sourceAnchorRef="")
        result = self.cls([ungrounded])
        self.assertEqual(result["classification"], "incomplete_search")
        self.assertIsNone(result["candidateId"])

    def test_normal_control_not_false_positive(self):
        f = self.cls([rule("R6")])
        self.assertEqual(f["classification"], "defined_direct")
        self.assertEqual(f["sourceAnchorRefs"], ["A-R6"])

    def test_unresolved_rule_evidence_is_preserved_for_questions(self):
        f = self.cls([rule("R", applies=None, sourceText="原文")])
        self.assertEqual(f["classification"], "incomplete_search")
        self.assertEqual(f["ruleEvidence"][0]["sourceText"], "原文")
        from sael.analysis.gap_questions_candidate import questions_from_findings
        q = questions_from_findings([f])[0]
        self.assertEqual(q["evidence"]["ruleEvidence"][0]["applies"], None)
        self.assertIsNone(q["expected"])

    def test_derived_from_general_rules(self):
        self.assertEqual(self.cls([rule("R3", kind="general"), rule("R5", kind="general")])["classification"],
                         "defined_derived")

    def test_mutation_missing_candidate_is_not_confirmed(self):
        f = self.cls([])
        self.assertEqual(f["classification"], "missing_candidate")
        self.assertEqual((f["review"], f["humanConfirmed"]), ("candidate", False))

    def test_unsearched_material_is_incomplete_not_missing(self):
        f = self.cls([], inspected=SRC[:2])
        self.assertEqual((f["classification"], f["missingUnits"]), ("incomplete_search", ["REQ-MSHR-006"]))

    def test_undecided_applicability_is_incomplete(self):
        self.assertEqual(self.cls([rule("R7", applies=None)])["classification"], "incomplete_search")
        self.assertEqual(self.cls([rule("R7", applies="false")])["classification"], "incomplete_search")

    def test_conflict_and_duplicate(self):
        f = self.cls([rule("R1"), rule("R2", expected="exclude")])
        self.assertEqual((f["classification"], f["alternativeInterpretations"]),
                         ("conflict_candidate", ["exclude", "include"]))
        self.assertEqual(self.cls([rule("R1"), rule("R2")])["classification"], "defined_direct")

    def test_typed_constraints_require_common_value(self):
        def constraint(rid, values):
            return rule(rid, expected="allowed " + str(values), valueType="integer", allowedValues=values)
        a, b, c = constraint("A", [0, 1]), constraint("B", [1, 2]), constraint("C", [0, 2])
        self.assertEqual(self.cls([a, b])["classification"], "defined_direct")
        self.assertEqual(self.cls([a, b, c])["classification"], "conflict_candidate")
        self.assertEqual(self.cls([a, rule("B")])["classification"], "incomplete_search")
        self.assertEqual(self.cls([constraint("A", [True])])["classification"], "incomplete_search")

    def test_ambiguous_interpretations(self):
        f = self.cls([rule("R1", interpretation="a"), rule("R2", expected="exclude", interpretation="b")])
        self.assertEqual(f["classification"], "ambiguous")

    def test_other_observable_not_covered_by_defined_one(self):
        f = self.cls([rule("R6")], p=probe(obs="free_slot"))
        self.assertEqual(f["classification"], "missing_candidate")

    def test_rtl_origin_rejected_and_bad_probe(self):
        with self.assertRaises(ValueError):
            self.cls([dict(rule("X"), origin="rtl")])
        with self.assertRaises(ValueError):
            ig.classify({}, [], SRC, "v1")

    def test_register_counts_separately(self):
        rules = [rule('R6')]
        out = ig.register([probe(), probe(obs="free_slot")], rules, search_manifest(SRC, rules), "v1")
        self.assertEqual((out["counts"]["defined_direct"], out["counts"]["missing_candidate"], out["total"]), (1, 1, 2))
        self.assertEqual(len(out["candidates"]), 1)

    def test_unapproved_rule_is_not_used_for_judgement(self):
        self.assertEqual(self.cls([rule("R6", approved=False)])["classification"], "incomplete_search")
        self.assertEqual(self.cls([rule("R6", approved="yes")])["classification"], "incomplete_search")

    def test_empty_source_scope_is_incomplete_not_missing(self):
        self.assertEqual(self.cls([], p=dict(probe(), requiredSourceRefs=[]))["classification"], "incomplete_search")

    def test_same_expectation_under_different_labels_is_not_ambiguous(self):
        f = self.cls([rule("R1", interpretation="a"), rule("R2", interpretation="b")])
        self.assertEqual(f["classification"], "defined_direct")

    def test_unknown_viewpoint_rejected(self):
        with self.assertRaises(ValueError):
            self.cls([rule("R6")], p=dict(probe(), viewpoint="priority"))

    def test_expand_probes_covers_every_viewpoint_per_observable(self):
        cases = {"merge+refill": {"phase": "same_edge", "observables": ["respond_list", "free_slot"]}}
        probes = ig.expand_probes("MSHR", "s1", cases, SRC)
        self.assertEqual(len(probes), 2 * len(ig.VIEWPOINTS))
        self.assertEqual({(p["observableRef"], p["viewpoint"]) for p in probes},
                         {(o, v) for o in ("respond_list", "free_slot") for v in ig.VIEWPOINTS})
        for p in probes:
            self.assertEqual(self.cls([rule("R6")], p=p)["classification"] in ig.CLASSES, True)

    def test_evaluate_pairs_keeps_rates_apart(self):
        rules = [rule('R6')]
        normal_ok = ig.classify(probe(), rules, search_manifest(SRC, rules), "v1")
        mutant_missing = ig.classify(probe(), [], search_manifest(SRC), "v1")
        unjudged = ig.classify(probe(), [], SRC[:1], "v1")
        out = ig.evaluate_pairs([("normal", normal_ok), ("mutant", mutant_missing), ("mutant", unjudged)])
        self.assertEqual(out["detectionRate"], 0.5)
        self.assertEqual(out["falsePositiveRate"], 0.0)
        self.assertAlmostEqual(out["unjudgedRate"], 1 / 3)
        self.assertEqual(out["counts"], dict(normal=1, mutant=2, unjudged=1))

    def test_explicit_priority_with_evidence_resolves_conflict(self):
        proof = dict(approved=True, scopeDigest='s1', sourceRef=SRC[0], sourceAnchorRef='priority-anchor', overrides=['R2'])
        f = self.cls([rule("R1"), rule("R2", expected="exclude"), rule("P1", priority=True, priorityEvidence=proof)])
        self.assertEqual((f["classification"], f["derivation"]), ("defined_direct", ["R1", "R2", "P1"]))

    def test_explicit_priority_without_evidence_stays_conflict(self):
        f = self.cls([rule("R1"), rule("R2", expected="exclude"), dict(rule("P1", priority=True), sourceAnchorRef="")])
        self.assertEqual(f["classification"], "incomplete_search")

    def test_cyclic_priority_stays_conflict(self):
        proof = dict(approved=True, scopeDigest='s1', sourceRef=SRC[0], sourceAnchorRef='priority-anchor')
        f = self.cls([rule("R1"), rule("P1", priority=True, priorityEvidence=dict(proof, overrides=['P2'])),
                      rule("P2", expected="exclude", priority=True, priorityEvidence=dict(proof, overrides=['P1']))])
        self.assertEqual(f["classification"], "conflict_candidate")

    def test_missing_or_stale_scope_and_unresolved_source_are_incomplete(self):
        for change in ({'scopeDigest': None}, {'scopeDigest': 'old'}, {'sourceRef': 'unread'}):
            result = self.cls([dict(rule('R1'), **change)])
            self.assertEqual(result['classification'], 'incomplete_search')
            self.assertIsNone(result['candidateId'])

    def test_search_requires_complete_versioned_manifest_and_resolved_anchor(self):
        manifest = search_manifest(SRC, [rule('R1')])
        for field, value in (('status', 'partial'), ('version', 'old'), ('scopeDigest', 'old'), ('contentHash', '')):
            bad = {k: dict(v) for k, v in manifest.items()}
            bad[SRC[0]][field] = value
            self.assertEqual(ig.classify(probe(), [rule('R1')], bad, 'v1')['classification'], 'incomplete_search')
        manifest[SRC[0]]['anchorRefs'] = []
        self.assertEqual(ig.classify(probe(), [rule('R1')], manifest, 'v1')['classification'], 'incomplete_search')
        self.assertEqual(ig.classify(probe(), [], SRC, 'v1')['classification'], 'incomplete_search')

    def test_evaluate_pairs_empty_denominator_is_none(self):
        out = ig.evaluate_pairs([])
        self.assertEqual((out["detectionRate"], out["falsePositiveRate"], out["unjudgedRate"]), (None, None, None))


if __name__ == "__main__":
    unittest.main()
