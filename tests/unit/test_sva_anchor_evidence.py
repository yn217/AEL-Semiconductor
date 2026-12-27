import unittest
from sael.verification.sva_adapter import anchor_evidence


def span(a, b):
    return dict(startLine=a, startColumn=1, endLine=b, endColumn=1)


class SvaAnchorEvidenceTest(unittest.TestCase):
    def test_overlap_preserves_components_and_never_claims_pass(self):
        row = dict(kind="assert", name="a", span=span(4, 8),
                   components=dict(implication="|->"))
        result = dict(items=[row, dict(kind="property", span=span(10, 12))],
                      conditional=False, parseDiagnostics=0, unexpandedMacros=1)
        view = anchor_evidence(result, span(6, 9))
        self.assertEqual(view["items"], [row])
        self.assertEqual(view["level"], "syntax_only")
        self.assertNotIn("status", view)
        self.assertEqual(view["unexpandedMacros"], 1)

    def test_exclusive_boundary_and_invalid_span(self):
        result = dict(items=[dict(span=span(1, 4))], conditional=False,
                      parseDiagnostics=0, unexpandedMacros=0)
        self.assertEqual(anchor_evidence(result, span(4, 5))["total"], 0)
        with self.assertRaises(ValueError):
            anchor_evidence(result, span(4, 4))
