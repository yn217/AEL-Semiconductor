"""#166: requirement -> VerificationPattern -> realized_by / observed_by artifacts, with broken hops hidden."""
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from combination_preview import related_links

ANCHOR = "ANC-SPEC-1"


def trace(name, source, relation, target, anchors=()):
    return dict(id=name, kind="Trace", lifecycle="draft", scope=["default"], relation=relation,
                **{"from": dict(id=source)}, to=dict(id=target),
                anchors=[dict(anchorId=a, role="stimulus", order=0) for a in anchors])


def model(traces, reviews=None, valid=None, resolved=("ANC-H", "ANC-SPEC-1"), kind="test"):
    requirement = dict(id="REQ-1", kind="Requirement", lifecycle="draft", sourceAnchors=[ANCHOR],
                       applicability=dict(profiles=["default"]))
    records = {
        "REQ-1": requirement,
        "VP-1": dict(id="VP-1", kind="VerificationPattern"),
        "ANC-H": dict(id="ANC-H", kind="Anchor", artifact="ART-T"),
        "ANC-D": dict(id="ANC-D", kind="Anchor", artifact="ART-D"),
        "ANC-SPEC-1": dict(id="ANC-SPEC-1", kind="Anchor", artifact="ART-SPEC"),
        "ART-T": dict(id="ART-T", kind="Artifact", artifactKind=kind),
        "ART-D": dict(id="ART-D", kind="Artifact", artifactKind="doc"),
        "ART-SPEC": dict(id="ART-SPEC", kind="Artifact", artifactKind="spec"),
    }
    for record in traces:
        records[record["id"]] = record
    return SimpleNamespace(
        by_kind={"Requirement": [requirement], "Trace": list(traces), "Review": []},
        profile="default", records=records,
        valid_traces=set(valid if valid is not None else (t["id"] for t in traces)),
        reviews=dict(reviews or {}), resolved=set(resolved),
        anchor_spans={a: dict(startLine=1, endLine=2) for a in ("ANC-H", "ANC-D", "ANC-SPEC-1")},
        preview_link_lock=threading.Lock(), preview_link_index=None)


REQ_VP = trace("TR-REQ-VP", "REQ-1", "verified_by", "VP-1")
VP_TEST = trace("TR-VP-T", "VP-1", "realized_by", "ART-T", anchors=["ANC-H"])


def pattern_items(m):
    return [l for l in related_links(m, {ANCHOR})[ANCHOR]["items"] if "patternId" in l]


class PatternLinkPath(unittest.TestCase):
    def test_requirement_reaches_realized_artifact_through_pattern(self):
        items = pattern_items(model([REQ_VP, VP_TEST]))
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual((item["patternId"], item["patternTraceId"], item["patternReviewState"]),
                         ("VP-1", "TR-REQ-VP", "proposed"))
        self.assertEqual((item["traceId"], item["artifact"], item["artifactKind"], item["relation"]),
                         ("TR-VP-T", "ART-T", "test", "realized_by"))
        self.assertEqual((item["requirementId"], item["reviewState"], item["anchorId"]),
                         ("REQ-1", "proposed", "ANC-H"))

    def test_observed_by_checker_is_reached_the_same_way(self):
        observed = trace("TR-VP-C", "VP-1", "observed_by", "ART-T", anchors=["ANC-H"])
        items = pattern_items(model([REQ_VP, observed], kind="checker"))
        self.assertEqual([i["relation"] for i in items], ["observed_by"])

    def test_rejected_requirement_pattern_link_hides_artifacts(self):
        items = pattern_items(model([REQ_VP, VP_TEST], reviews={"TR-REQ-VP": dict(decision="rejected")}))
        self.assertEqual(items, [])

    def test_rejected_pattern_artifact_link_is_hidden(self):
        items = pattern_items(model([REQ_VP, VP_TEST], reviews={"TR-VP-T": dict(decision="rejected")}))
        self.assertEqual(items, [])

    def test_invalid_requirement_pattern_trace_is_not_followed(self):
        items = pattern_items(model([REQ_VP, VP_TEST], valid={"TR-VP-T"}))
        self.assertEqual(items, [])

    def test_unresolved_artifact_anchor_is_not_shown(self):
        items = pattern_items(model([REQ_VP, VP_TEST], resolved=("ANC-SPEC-1",)))
        self.assertEqual(items, [])

    def test_unsupported_artifact_kind_is_not_shown(self):
        doc = trace("TR-VP-D", "VP-1", "realized_by", "ART-D", anchors=["ANC-D"])
        self.assertEqual(pattern_items(model([REQ_VP, doc])), [])

    def test_approved_artifact_keeps_proposed_pattern_state_distinct(self):
        items = pattern_items(model([REQ_VP, VP_TEST], reviews={"TR-VP-T": dict(decision="approved")}))
        self.assertEqual(len(items), 1)
        self.assertEqual((items[0]["reviewState"], items[0]["patternReviewState"]), ("approved", "proposed"))

    def test_pattern_without_requirement_link_reaches_nothing(self):
        self.assertEqual(pattern_items(model([VP_TEST])), [])


if __name__ == "__main__":
    unittest.main()
