import unittest

from formal_translation_audit import audit, summary, result_applicability


class TranslationAuditTests(unittest.TestCase):
    def test_result_applicability_respects_direction_and_replay(self):
        spec = dict(types={"a": {"kind": "bool"}}, evidence={"e": {}}, approximation="OVER")
        mapping = dict(symbol="a", method="OVER", evidenceRefs=["e"], type={"kind": "bool"}, reason="abstract")
        declared = dict(spec, translationManifest=[mapping])
        self.assertEqual(result_applicability(spec, dict(result="UNSAT"))["usage"], "TRANSLATION_REVIEW_REQUIRED")
        self.assertEqual(result_applicability(declared, dict(result="UNSAT"))["usage"], "DECLARED_PROOF_CANDIDATE")
        self.assertEqual(result_applicability(declared, dict(result="SAT", replay="CONFIRMED"))["usage"], "NEEDS_SOURCE_REPLAY")
        under = dict(declared, approximation="UNDER", translationManifest=[dict(mapping, method="UNDER")])
        self.assertEqual(result_applicability(under, dict(result="UNSAT"))["usage"], "MODEL_ONLY")
        self.assertEqual(result_applicability(under, dict(result="SAT", replay="CONFIRMED"))["usage"], "DECLARED_WITNESS_CANDIDATE")
        self.assertEqual(result_applicability(dict(under, approximation="EXACT"), dict(result="UNSAT"))["usage"],
                         "TRANSLATION_REVIEW_REQUIRED")

    def test_unknown_and_declared_do_not_prove_source_equivalence(self):
        spec = dict(types={"a": {"kind": "bool"}}, evidence={"e": {}})
        self.assertEqual(summary(spec)["status"], "UNKNOWN")
        mapping = dict(symbol="a", method="EXACT", evidenceRefs=["e"], type={"kind": "bool"},
                       sequential=True, clock="clk", reset="rst_n", phase="sample", reason="explicit mapping")
        result = audit(dict(spec, translationManifest=[mapping]))
        self.assertEqual(result["status"], "DECLARED")
        self.assertEqual(result["sourceEquivalence"], "NOT_ESTABLISHED")
        incomplete = audit(dict(spec, translationManifest=[dict(mapping, method="UNSUPPORTED", phase=None)]))
        self.assertIn("phase_unrecorded:a", incomplete["issues"])
        self.assertIn("unsupported:a", incomplete["issues"])

    def test_bad_refs_and_duplicates_rejected(self):
        spec = dict(types={"a": {"kind": "bool"}}, evidence={"e": {}})
        m = dict(symbol="a", method="EXACT", evidenceRefs=["e"])
        for manifest in ([dict(m, evidenceRefs=["missing"])], [m, m]):
            with self.assertRaises(ValueError):
                audit(dict(spec, translationManifest=manifest))


if __name__ == "__main__":
    unittest.main()
