import tests  # checkout bootstrap
import unittest

from sael.core.uvm_adapter import anchor_evidence


def span(a, b):
    return dict(startLine=a, startColumn=1, endLine=b, endColumn=1)


class AnchorEvidenceTest(unittest.TestCase):
    def test_expression_pages_are_independent_of_syntax_pages(self):
        from sael.core.uvm_adapter import SyntaxResult
        row = dict(kind="task", span=span(1, 100))
        result = SyntaxResult(dict(items=[row], conditional=False, parseDiagnostics=0))
        result.review_sites = {id(row): SyntaxResult(dict(items=[
            dict(kind="comparison", span=span(i, i + 1)) for i in range(2, 70)]))}
        first = anchor_evidence(result, span(1, 100))
        second = anchor_evidence(result, span(1, 100), site_offset=24)
        self.assertEqual(first["items"][0]["reviewSiteCount"], 68)
        self.assertEqual(second["items"][0]["reviewSites"][0]["span"], span(26, 27))
        self.assertEqual(second["total"], 1)
        with self.assertRaises(ValueError):
            anchor_evidence(result, span(1, 100), site_offset=-1)

    def test_repeated_pages_reuse_bounded_job_local_ranges(self):
        import json
        from sael.core.uvm_adapter import SyntaxResult
        from sael.verification.sva_adapter import anchor_evidence as sva
        class Rows(list):
            scans = 0
            def __iter__(self):
                self.scans += 1
                return super().__iter__()
        for read in (anchor_evidence, sva):
            rows = Rows(dict(kind="call", span=span(i, i+1)) for i in range(1, 101))
            result = SyntaxResult(dict(items=rows, conditional=False, parseDiagnostics=0, unexpandedMacros=0))
            first = read(result, span(1, 100))
            scans = rows.scans
            read(result, span(1, 100), offset=first["nextOffset"])
            self.assertEqual(rows.scans, scans)
            for start in range(2, 15):
                read(result, span(start, 100))
            self.assertEqual(len(result.ranges), 8)
            self.assertNotIn("ranges", json.loads(json.dumps(result)))

    def test_bounded_pages_for_both_parsers(self):
        from sael.verification.sva_adapter import anchor_evidence as sva
        result = dict(items=[dict(kind="call", name=str(i), span=span(i, i+1)) for i in range(1, 90)],
                      conditional=False, parseDiagnostics=0, unexpandedMacros=0)
        for read in (anchor_evidence, sva):
            offset, names = 0, []
            while offset is not None:
                page = read(result, span(5, 87), offset=offset)
                names.extend(r["name"] for r in page["items"])
                self.assertEqual(page["total"], 82)
                offset = page["nextOffset"]
            self.assertEqual(names, list(map(str, range(5, 87))))
            with self.assertRaises(ValueError):
                read(result, span(5, 87), offset=-1)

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
