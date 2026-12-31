"""SEC-019 candidate: reference extraction, resolution, multi-hop, coverage, stale."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import reference_resolution as rr


def el(occ, kind, label, text, scope=None):
    return {"occurrenceId": occ, "sourceId": "S-" + occ, "kind": kind, "label": label, "text": text, "scope": scope}


def fifo_docs():
    return {"DOC-FIFO": {"revisionId": "REV-A", "elements": [
        el("OCC-WR", "section", "4.2", "Fullでない場合はWrite要求を受理する。ただし2.1節に従う。共通Reset仕様に従う"),
        el("OCC-RST", "section", "2.1", "Reset中は要求を受理しない。表2-3を参照"),
        el("OCC-T23", "table", "2-3", "Reset解除後2 cycleは受理禁止。脚注1を参照"),
        el("OCC-FN1", "footnote", "1", "debug profileを除く"),
    ]}}


class ReferenceResolutionTest(unittest.TestCase):
    def test_unavailable_approved_reference_is_not_traversed(self):
        edge = dict(referenceId='R', sourceOccurrenceId='A', resolutionState='RESOLVED',
                    reviewState='APPROVED', availabilityState='MISSING',
                    targetCandidates=[dict(occurrenceId='B')])
        result = rr.trace_reviewed([edge], 'A')
        self.assertEqual(result['paths'], [])

    def test_markdown_anchors_and_approved_aliases_are_document_scoped(self):
        target = el('T', 'section', '2', 'Reset rules')
        target.update(anchor='reset-rules', aliases=[{'label': 'Reset', 'approved': True},
                                                       {'label': 'draft', 'approved': False}])
        index = rr.build_index({'D': {'revisionId': 'R', 'elements': [target]}})
        mention = rr.extract_references({'text': '[Reset](#reset-rules)'})[0]
        self.assertEqual(rr.resolve(mention, 'D', index, revision_constraint='R')['resolutionState'], 'RESOLVED')
        self.assertEqual(rr.resolve(mention, 'OTHER', index, revision_constraint='R')['resolutionState'], 'NOT_FOUND')
        self.assertIn(('section', 'Reset'), index)
        self.assertNotIn(('section', 'draft'), index)

    def test_explicit_section_table_figure_footnote(self):
        refs = rr.extract_references(el("O", "section", "1", "2.1節、表2-3、図4-1、脚注1"))
        self.assertEqual({(r["referenceKind"], r["label"]) for r in refs},
                         {("REF-001", "2.1"), ("REF-002", "2-3"), ("REF-003", "4-1"), ("REF-005", "1")})
        self.assertTrue(all(r["origin"] == "EXPLICIT" for r in refs))

    def test_implicit_mention_stays_candidate(self):
        res = rr.trace(fifo_docs(), "OCC-WR", max_depth=5)
        implicit = [e for e in res["edges"] if e["origin"] == "CANDIDATE"]
        self.assertEqual(len(implicit), 1)
        self.assertEqual(implicit[0]["resolutionState"], "PENDING")
        self.assertEqual(implicit[0]["relationKind"], "CANDIDATE_RELATED")
        self.assertEqual(implicit[0]["applicabilityState"], "UNKNOWN")

    def test_fifo_multihop_reaches_footnote(self):
        res = rr.trace(fifo_docs(), "OCC-WR", max_depth=5)
        self.assertEqual(set(res["visited"]), {"OCC-WR", "OCC-RST", "OCC-T23", "OCC-FN1"})
        self.assertEqual(res["frontier"], [])

    def test_depth_limit_keeps_frontier(self):
        res = rr.trace(fifo_docs(), "OCC-WR", max_depth=1)
        self.assertEqual([f["occurrenceId"] for f in res["frontier"]], ["OCC-T23"])
        self.assertEqual(res["frontier"][0]["reason"], "DEPTH_LIMIT")
        self.assertNotIn("OCC-T23", res["visited"])

    def test_cycle_terminates_without_contradiction_claim(self):
        docs = {"D": {"revisionId": "R", "elements": [
            el("A", "section", "1", "2節を参照"), el("B", "section", "2", "1節を参照")]}}
        res = rr.trace(docs, "A", max_depth=10)
        self.assertEqual(res["cycles"], [["A", "B", "A"]])
        self.assertEqual(set(res["visited"]), {"A", "B"})

    def test_duplicate_label_is_ambiguous(self):
        docs = {"D": {"revisionId": "R", "elements": [
            el("S1", "section", "3", "x", scope="IP-A"), el("S2", "section", "3", "y", scope="IP-B"),
            el("A", "section", "9", "3節を参照")]}}
        res = rr.trace(docs, "A", max_depth=3)
        self.assertEqual(res["edges"][0]["resolutionState"], "AMBIGUOUS")
        self.assertEqual(len(res["edges"][0]["targetCandidates"]), 2)

    def test_scope_limited_unique_target_not_auto_resolved(self):
        docs = {"D": {"revisionId": "R", "elements": [
            el("S1", "section", "3", "x", scope="IP-A"), el("A", "section", "9", "3節を参照")]}}
        res = rr.trace(docs, "A", max_depth=3)
        self.assertEqual(res["edges"][0]["resolutionState"], "AMBIGUOUS")

    def test_not_found_and_search_incomplete_and_unreadable(self):
        index = rr.build_index(fifo_docs())
        m = rr.extract_references(el("O", "section", "1", "7.7節"))[0]
        self.assertEqual(rr.resolve(m, "DOC-FIFO", index)["resolutionState"], "NOT_FOUND")
        idx = rr.build_index({"D": {"revisionId": "R", "elements": [
            el("a", "section", "3", "", "x"), el("b", "section", "3", "", "y"), el("c", "section", "3", "", "z")]}})
        m3 = rr.extract_references(el("O", "section", "1", "3節"))[0]
        self.assertEqual(rr.resolve(m3, "D", idx, search_limit=2)["resolutionState"], "SEARCH_INCOMPLETE")
        self.assertEqual(rr.resolve(m3, "D", idx, unreadable_regions=("REF-001",))["availabilityState"], "UNREADABLE")

    def test_revision_mismatch_not_resolved(self):
        index = rr.build_index(fifo_docs())
        m = rr.extract_references(el("O", "section", "1", "2.1節"))[0]
        self.assertEqual(rr.resolve(m, "DOC-FIFO", index, revision_constraint="REV-B")["resolutionState"], "NOT_FOUND")

    def test_multiple_paths_are_recorded_and_target_not_refetched(self):
        docs = {"D": {"revisionId": "R", "elements": [
            el("A", "section", "1", "2節と3節を参照"), el("B", "section", "2", "4節を参照"),
            el("C", "section", "3", "4節を参照"), el("E", "section", "4", "end")]}}
        res = rr.trace(docs, "A", max_depth=5)
        self.assertEqual(len(res["pathsPerOccurrence"]["E"]), 2)
        self.assertEqual(res["visited"].count("E"), 1)

    def test_review_axes_are_independent_and_ai_cannot_approve(self):
        res = rr.trace(fifo_docs(), "OCC-WR", max_depth=5)
        edge = next(e for e in res["edges"] if e["resolutionState"] == "RESOLVED")
        self.assertEqual((edge["semanticState"], edge["reviewState"]), ("PENDING", "PENDING"))
        with self.assertRaises(ValueError):
            rr.update_edge(edge, {"kind": "AI", "id": "m"}, reviewState="APPROVED")
        rr.update_edge(edge, {"kind": "AI", "id": "m"}, semanticState="CONFIRMED", relationKind="CONSTRAINS")
        self.assertEqual(edge["reviewState"], "PENDING")
        self.assertEqual(len(edge["history"]), 1)

    def test_applicability_false_requires_evidence_and_approval(self):
        res = rr.trace(fifo_docs(), "OCC-WR", max_depth=5)
        edge = next(e for e in res["edges"] if e["resolutionState"] == "RESOLVED")
        with self.assertRaises(ValueError):
            rr.update_edge(edge, {"kind": "HUMAN", "id": "h"}, applicabilityState="FALSE")
        rr.update_edge(edge, {"kind": "HUMAN", "id": "h"}, applicabilityState="FALSE",
                       evidenceRefs=["EVID-1"], reviewState="APPROVED")

    def test_implicit_candidate_cannot_be_promoted_by_ai(self):
        res = rr.trace(fifo_docs(), "OCC-WR", max_depth=5)
        edge = next(e for e in res["edges"] if e["origin"] == "CANDIDATE")
        with self.assertRaises(ValueError):
            rr.update_edge(edge, {"kind": "AI", "id": "m"}, relationKind="CONSTRAINS")

    def test_coverage_denominators_and_null(self):
        res = rr.trace(fifo_docs(), "OCC-WR", max_depth=5)
        cov = rr.coverage(res["edges"], source_scan_complete=False)
        self.assertEqual(cov["denominatorState"], "PROVISIONAL")
        self.assertEqual(cov["resolution"], {"numerator": 3, "denominator": 4})
        self.assertEqual(cov["semantic"], {"numerator": 0, "denominator": 3})
        self.assertEqual(len(cov["unknownApplicability"]), 4)
        empty = rr.coverage([], source_scan_complete=True)
        self.assertIsNone(empty["resolution"])
        self.assertEqual(empty["denominatorState"], "FINAL")

    def test_revision_change_marks_dependents_stale_and_keeps_history(self):
        res = rr.trace(fifo_docs(), "OCC-WR", max_depth=5)
        stale = rr.mark_stale(res["edges"], {"DOC-FIFO": "REV-B"})
        self.assertEqual(set(stale), {edge["referenceId"] for edge in res["edges"]
                                      if edge["sourceDocumentId"] == "DOC-FIFO"})
        e = next(x for x in res["edges"] if x["referenceId"] in stale)
        self.assertEqual((e["resolutionState"], e["reviewState"]), ("STALE", "STALE"))
        self.assertEqual(e["targetCandidates"][0]["revisionId"], "REV-A")
        self.assertEqual(e["history"][-1]["before"]["resolutionState"], "RESOLVED")

    def test_source_documents_not_mutated(self):
        docs = fifo_docs()
        before = copy.deepcopy(docs)
        rr.trace(docs, "OCC-WR", max_depth=5)
        self.assertEqual(docs, before)


if __name__ == "__main__":
    unittest.main()
