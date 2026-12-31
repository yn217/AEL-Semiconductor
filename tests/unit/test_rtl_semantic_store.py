import copy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys
from threading import Lock
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import rtl_semantic_store as store


class SemanticStoreTests(unittest.TestCase):
    def test_requirement_execution_never_inherits_an_unlinked_or_missing_result(self):
        self.model.execution = {"R": "pass"}
        self.model.execution_audit = {"R": {"checkpointCount": 2, "counts": {"PASS": 2}}}
        self.assertIsNone(store.requirement_execution(self.model, "R", "CANDIDATE"))
        self.assertIsNone(store.requirement_execution(self.model, "other", "LINKED"))
        result = store.requirement_execution(self.model, "R", "LINKED")
        self.assertEqual((result["scope"], result["requirementId"], result["state"]), ("requirement", "R", "pass"))

    def test_execution_pages_are_limited_to_linked_requirement_checkpoints(self):
        self.model.execution_keys = {"R": [("P", "C")], "OTHER": [("P2", "C2")]}
        index = SimpleNamespace(page=lambda *args, **kwargs: dict(
            state="pass", auditState="SUSPECT", total=1,
            items=[dict(runId="run", status="pass", freshness="current", provenance="imported")]))
        with patch.object(store, "context", return_value={"requirementExecution": {"requirementId": "R"}}):
            page = store.execution_page(self.model, "T", "top.u", index)
            self.assertEqual((page["scope"], page["items"][0]["auditState"]), ("requirement", "SUSPECT"))
            self.assertEqual(store.execution_records(self.model, "T", "top.u", index, "P", "C")["total"], 1)
            with self.assertRaises(ValueError):
                store.execution_records(self.model, "T", "top.u", index, "P2", "C2")
        with patch.object(store, "context", return_value={"requirementExecution": None}):
            self.assertFalse(store.execution_page(self.model, "T", "top.u", index)["available"])

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.model = SimpleNamespace(root=Path(self.tmp.name), profile="default", snapshot_id="s1",
            _rtl_instance_lock=Lock(), _rtl_instances=None, by_kind={"Component": []}, typed_components={},
            resolved={"A", "S"}, anchor_spans={"A": dict(startLine=2, startColumn=1, endLine=2, endColumn=5),
                                               "S": dict(startLine=1, startColumn=1, endLine=1, endColumn=5)},
            sources={"RTL": SimpleNamespace(hash="h"), "SPEC": SimpleNamespace(hash="s")},
            records={
                "T": dict(kind="Trace", relation="implemented_by", scope=["default"],
                          **{"from": {"id": "R"}, "to": {"id": "RTL"}}, anchors=[{"anchorId": "A"}]),
                "R": dict(id="R", kind="Requirement", title="Req", statement="guard", applicability={"profiles": ["default"]},
                          sourceAnchors=["S"]),
                "RTL": dict(id="RTL", kind="Artifact", artifactKind="rtl", path="a.sv", hash="h", profiles=["default"]),
                "A": dict(id="A", artifact="RTL"), "S": dict(id="S", artifact="SPEC")})
        self.info = dict(targetDigest="digest", reviewState="approved")
        for name, value in (("_eligible", True), ("describe", self.info)):
            p = patch.object(store.reviews, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def test_cas_replay_and_stale_are_independent_of_link(self):
        p = dict(snapshotId="s1", profileId="default", traceId="T", instance="top.u", traceDigest="digest",
                 aspect="guard", state="PARTIAL", reason="reviewed guard", version=0, key="request-key-00001")
        self.assertEqual(store.read(self.model, "T", "top.u")["judgments"]["guard"]["state"], "UNKNOWN")
        saved = store.write(self.model, p, "engineer")
        self.assertEqual(saved["version"], 1)
        self.assertEqual(store.write(self.model, p, "engineer"), saved)
        with self.assertRaises(ValueError):
            store.write(self.model, dict(p, key="request-key-00002"), "engineer")
        self.model.snapshot_id = "s2"
        judgment = store.read(self.model, "T", "top.u")["judgments"]["guard"]
        self.assertEqual((judgment["freshness"], judgment["state"], judgment["version"]), ("STALE", "UNKNOWN", 1))

    def test_unapproved_link_cannot_receive_semantic_judgment(self):
        self.info["reviewState"] = "proposed"
        p = dict(snapshotId="s1", profileId="default", traceId="T", instance="top.u", traceDigest="digest",
                 aspect="effect", state="MATCH", reason="r", version=0, key="request-key-00003")
        with self.assertRaisesRegex(ValueError, "Approve"):
            store.write(self.model, p, "engineer")

    def test_stale_link_is_not_presented_as_candidate_or_semantic_match(self):
        self.info['reviewState'] = 'stale'
        result = store.read(self.model, 'T', 'top.u')
        self.assertEqual(result['context']['linkState'], 'STALE')
        self.assertEqual(result['judgments']['guard']['state'], 'UNKNOWN')

    def test_match_requires_explicit_resolved_component_path(self):
        p = dict(snapshotId="s1", profileId="default", traceId="T", instance="top.u", traceDigest="digest",
                 aspect="effect", state="MATCH", reason="r", version=0, key="request-key-00004")
        with self.assertRaisesRegex(ValueError, "Resolve"):
            store.write(self.model, p, "engineer")
        component = dict(id="C", kind="Component", profiles=["default"], extensions={"semiconductor": {
            "rtlArtifactId": "RTL", "rtlTopModule": "top", "rtlInstancePath": ["u"], "rtlModule": "fifo"}})
        self.model.by_kind["Component"].append(component)
        self.model.records["C"] = component
        self.model.typed_components["C"] = dict(instanceCheck=dict(status="matched", module="fifo", parameters={}, ports={}))
        self.model._rtl_instances = None
        self.assertEqual(store.instance_evidence(self.model, "RTL", "top.u")["status"], "PATH_RESOLVED")
        self.assertEqual(store.write(self.model, p, "engineer")["state"], "MATCH")


if __name__ == "__main__":
    unittest.main()
