import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import finding_workbench as wb


class FindingWorkbenchTests(unittest.TestCase):
    def test_review_and_history(self):
        scope = dict(coverageScopeId="scope", snapshotId="s", profileId="p", generation=1,
                     documents=[], entries=[])
        source = dict(kind="formal", digest="source", evidenceRefs=["e"], pointer=dict(kind="formal"))
        manifest = dict(searchedRanges=["occ"], unanalyzedRanges=[], unresolvedReferenceRefs=[], truncated=False)
        with tempfile.TemporaryDirectory() as tmp, patch.object(wb, "upstream", return_value=source), \
                patch.object(wb, "bound_evidence", return_value={"e": {"quote": "text"}}), \
                patch.object(wb, "search_manifest", return_value=manifest):
            Path(tmp, ".sael", "coverage").mkdir(parents=True)
            def apply(command, actor):
                p = wb.action(tmp, scope, "finding-preview", actor, "reason", dict(command=command))
                return wb.action(tmp, scope, "finding-apply", actor, "reason",
                                 dict(command=command, previewDigest=p["previewDigest"]))
            def cmd(action, revision, **kw):
                return dict(action=action, findingId="F1", expectedRevisions={"F1": revision}, **kw)
            apply(cmd("ingest", 0, source={}, evidence=[{}], candidate=dict(
                symptom="UNDEFINED_OUTPUT", causeCandidates=["GAP-004"], target="accept",
                condition={"full": True}, searchManifestRef="run")), "author")
            for revision, state in enumerate(("TRIAGED", "INVESTIGATING", "REVIEW_PENDING"), 1):
                apply(cmd("transition", revision, to=state), "author")
            axes = {k: dict(state="CHECKED", reason="checked") for k in wb.REVIEW_AXES}
            apply(cmd("review", 4, evidenceRefs=["e"], axes=axes, verdict="CONFIRM",
                      searchRunId="run", unresolvedReferenceRefs=[]), "reviewer")
            with self.assertRaises(ValueError):
                apply(cmd("transition", 5, to="CONFIRMED", info=dict(rootCause="GAP-004", authority="designer")), "reviewer")
            apply(cmd("transition", 5, to="CONFIRMED", info=dict(rootCause="GAP-004", authority="designer")), "designer")
            d = wb.action(tmp, scope, "finding-detail", "designer", "reason", dict(findingId="F1"))
            self.assertEqual(d["finding"]["status"], "CONFIRMED")
            self.assertEqual(len(d["history"]), 6)

    def test_changed_or_missing_detector_invalidates_non_graph_finding(self):
        finding = dict(source=dict(kind="sequence", digest="old", pointer=dict(kind="sequence", runId="R")))
        with patch.object(wb, "upstream", return_value=dict(digest="old")):
            self.assertFalse(wb.source_changed("unused", "binding", finding))
        with patch.object(wb, "upstream", return_value=dict(digest="new")):
            self.assertTrue(wb.source_changed("unused", "binding", finding))
        with patch.object(wb, "upstream", side_effect=ValueError("unavailable")):
            self.assertTrue(wb.source_changed("unused", "binding", finding))
        finding["sourceBases"] = [dict(kind="formal", digest="second", pointer=dict(kind="formal"))]
        with patch.object(wb, "upstream", side_effect=[dict(digest="old"), dict(digest="changed")]):
            self.assertTrue(wb.source_changed("unused", "binding", finding))


if __name__ == "__main__":
    unittest.main()
