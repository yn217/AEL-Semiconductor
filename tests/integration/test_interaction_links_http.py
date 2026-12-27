"""#166: expectation cells reach RTL / SVA artifacts through Traces, and approved links differ from proposals.
The project is an isolated copy of sync_fifo with extra Trace and Review records added only here."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

SVA_TRACE, TEST_TRACE, REJECTED_TRACE = "TR-LNK-SVA", "TR-LNK-TEST", "TR-LNK-REJ"


def trace(name, requirement, artifact, anchor):
    return dict(schemaVersion=1, kind="Trace", id=name, title=name, revision=1, lifecycle="draft", owner="fixture",
                **{"from": dict(id=requirement)}, relation="verified_by", to=dict(id=artifact),
                anchors=[dict(anchorId=anchor, role="verification", order=0)], role="verification",
                rationale="synthetic link for the #166 test", scope=["default"], origin="manual")


def build(directory):
    project = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(directory) / "fifo")
    sidecar = project / ".sael"
    for record in (trace(SVA_TRACE, "REQ-FIFO-007", "ART-SVA", "ANC-SVA-A-WRITE-HOLD"),
                   trace(TEST_TRACE, "REQ-FIFO-007", "ART-FIFO-SCOREBOARD", "ANC-SB-ACCEPT"),
                   trace(REJECTED_TRACE, "REQ-FIFO-003-A", "ART-SVA", "ANC-SVA-A-READ-HOLD")):
        (sidecar / "traces" / (record["id"] + ".json")).write_text(json.dumps(record), encoding="utf-8")
    base = model_loader.load(project)
    (sidecar / "reviews").mkdir(exist_ok=True)
    for target, decision in (("TR-RTL-003-A", "approved"), (SVA_TRACE, "approved"),
                             ("TR-VP-003-01-003-B", "approved"), (REJECTED_TRACE, "rejected")):
        review = dict(schemaVersion=1, kind="Review", id="REV-LNK-" + target, revision=1, title="Test fixture only",
                      reviewer="fixture", owner="fixture", lifecycle="reviewed", targetId=target,
                      targetDigest=base.target_digest(target), profileDigest=model_loader.digest(base.profiles[base.profile]),
                      previousReviewId=None, decision=decision, reason="synthetic review for the #166 test",
                      reviewedAt="2026-01-01T00:00:00Z")
        (sidecar / "reviews" / (review["id"] + ".json")).write_text(json.dumps(review), encoding="utf-8")
    return project


class InteractionLinksHTTP(unittest.TestCase):
    def fetch(self, **query):
        request = Request(self.base_url + "/api/v1/interaction-preview?" + urlencode(
            dict(snapshot=self.revision, **query)), headers={"X-SAEL-Session": self.state.token})
        with urlopen(request, timeout=10) as response:
            return json.loads(response.read())

    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        project = build(cls.directory.name)
        model = model_loader.load(project)
        cls.model_fatal = [d for d in model.diagnostics if d["blocking"] and d["entityId"] != TEST_TRACE]
        cls.rejected_ids = {d["entityId"] for d in model.diagnostics if d["ruleId"] == "TRC-002"}
        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass
        cls.server = serve.WorkbenchHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.project, cls.server.profile = project, None
        cls.server.task_providers, cls.server.task_adapters = (), {}
        cls.state = cls.server.state = serve.State(cls.server)
        cls.revision = cls.state.publish(model).snapshot_id
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)
        cls.directory.cleanup()

    def test_cells_reach_rtl_and_sva_artifacts_with_review_state(self):
        self.assertEqual({d["entityId"] for d in self.model_fatal}, set())
        links = self.fetch(case="OPC-FIFO-01", start=0, size=5)["relatedLinks"]
        items = links["ANC-SPEC-007"]["items"]
        self.assertIn((SVA_TRACE, "sva", "verified_by", "approved"), summary_kinds(items))
        self.assertEqual(sum(1 for l in items if l["traceId"] == "TR-RTL-007"), 2)
        sva = next(l for l in items if l["traceId"] == SVA_TRACE)
        self.assertEqual((sva["artifact"], sva["requirementId"]), ("ART-SVA", "REQ-FIFO-007"))
        self.assertTrue(sva["span"]["startLine"] > 0)

    def test_approved_is_distinct_from_proposed_and_rejected_is_hidden(self):
        links = self.fetch(case="OPC-FIFO-01", start=0, size=5)["relatedLinks"]
        self.assertIn(("TR-RTL-003-A", "approved"), summary_states(links["ANC-SPEC-003-A"]))
        self.assertIn(("TR-CP-003-01-CP-01", "proposed"), summary_states(links["ANC-SPEC-003-A"]))
        shown = {l["traceId"] for g in links.values() for l in g["items"]}
        self.assertNotIn(REJECTED_TRACE, shown)

    def test_requirement_to_test_artifact_trace_is_invalid_and_never_shown(self):
        self.assertIn(TEST_TRACE, self.rejected_ids)
        links = self.fetch(case="OPC-FIFO-01", start=0, size=5)["relatedLinks"]
        shown = {l["traceId"] for g in links.values() for l in g["items"]}
        self.assertNotIn(TEST_TRACE, shown)

    def test_cell_reaches_pattern_stimulus_code_through_requirement_pattern_trace(self):
        links = self.fetch(case="OPC-FIFO-01", start=0, size=5)["relatedLinks"]
        hops = [l for l in links["ANC-SPEC-003-A"]["items"] if l.get("patternId") == "VP-FIFO-003-01"]
        self.assertTrue(hops)
        hop = next(h for h in hops if h["relation"] == "observed_by")
        self.assertIn(hop["artifactKind"], ("sva", "checker", "coverage", "test", "uvm"))
        self.assertEqual((hop["patternTraceId"], hop["patternReviewState"], hop["requirementId"]),
                         ("TR-VP-003-01-003-A", "proposed", "REQ-FIFO-003-A"))
        self.assertEqual(hop["reviewState"], "proposed")
        self.assertTrue(hop["span"]["startLine"] > 0)

    def test_cell_can_open_pattern_without_code_trace_and_distinguishes_review(self):
        patterns = self.fetch(case="OPC-FIFO-01", start=0, size=5)["relatedPatterns"]
        proposed = next(p for p in patterns["ANC-SPEC-003-A"] if p["patternId"] == "VP-FIFO-003-01")
        approved = next(p for p in patterns["ANC-SPEC-003-B"] if p["patternId"] == "VP-FIFO-003-01")
        self.assertEqual((proposed["requirementId"], proposed["reviewState"]), ("REQ-FIFO-003-A", "proposed"))
        self.assertEqual((approved["requirementId"], approved["reviewState"]), ("REQ-FIFO-003-B", "approved"))

    def test_unknown_case_is_rejected(self):
        with self.assertRaises(HTTPError) as error:
            self.fetch(case="OPC-NO-SUCH", start=0, size=5)
        self.assertIn(error.exception.code, (400, 404))


def summary_states(group):
    return [(l["traceId"], l["reviewState"]) for l in group["items"]]


def summary_kinds(items):
    return [(l["traceId"], l["artifactKind"], l["relation"], l["reviewState"]) for l in items]


if __name__ == "__main__":
    unittest.main()
