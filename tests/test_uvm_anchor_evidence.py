import unittest

from sael.core.uvm_adapter import anchor_evidence


def span(a, b):
    return dict(startLine=a, startColumn=1, endLine=b, endColumn=1)


class AnchorEvidenceTest(unittest.TestCase):
    def test_intersection_and_bounded_static_context(self):
        result = dict(items=[
            dict(kind="class", name="driver", span=span(1, 20), role="uvm_driver"),
            dict(kind="call", name="drive", span=span(5, 6)),
            dict(kind="call", name="other", span=span(10, 11)),
        ], conditional=True, parseDiagnostics=0)
        view = anchor_evidence(result, span(5, 7), limit=1)
        self.assertEqual(view["total"], 2)
        self.assertTrue(view["truncated"])
        self.assertEqual(view["items"][0]["role"], "uvm_driver")
        self.assertEqual(view["level"], "syntax_only")
        self.assertFalse(view["macrosExpanded"])
        self.assertTrue(view["conditional"])

    def test_end_is_exclusive(self):
        result = dict(items=[dict(kind="call", span=span(1, 5))],
                      conditional=False, parseDiagnostics=0)
        self.assertEqual(anchor_evidence(result, span(5, 6))["total"], 0)
        with self.assertRaises(ValueError):
            anchor_evidence(result, span(5, 5))
