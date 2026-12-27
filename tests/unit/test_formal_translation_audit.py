import unittest

from formal_translation_audit import audit, summary


class TranslationAuditTests(unittest.TestCase):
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
