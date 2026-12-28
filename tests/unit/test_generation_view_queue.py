from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json

from ai_generation_view import page
from ai_generation_queue import start_run, process_reviewed_batch
from ai_verification_generation import target_key
import exploration_queue as queue
from unit.test_generation_persistence import structured_candidate


def test_generation_view_reads_only_matching_persisted_results():
    req = dict(id="REQ-1", kind="Requirement", verificationScope="leaf",
               statement="Reject writes when full", acceptance=[dict(id="AC")], sourceAnchors=["A1"])
    ob = dict(id="OB-1", requirementId="REQ-1", acceptanceId="AC", profileId="P1",
              viewpoint="BND", viewpointVersion=1, applicability="applicable", sourceAnchorRefs=["A1"])
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        model = SimpleNamespace(root=root, config={"projectId": "P"}, snapshot_id="S1", profile="P1",
                                resolved={"A1"}, records={"REQ-1": req, "A1": dict(kind="Anchor", artifact="SPEC"),
                                                         "SPEC": dict(kind="Artifact", artifactKind="spec")},
                                by_kind={"VerificationObligation": [ob, dict(ob, id="OB-2")]})
        assert page(model, "REQ-1")["queue"] is None
        path = root / ".sael-workbench" / "verification-generation.sqlite"
        path.parent.mkdir()
        conn = queue.open_queue(str(path))
        try:
            keys = [target_key("OB-1", "P1", "v1"), target_key("OB-2", "P1", "v1")]
            run = dict(runId="G", projectId="P", snapshotId="S1", profileId="P1",
                       planId="PL", planRevision=1, inputDigest="d1")
            t = lambda n: "2026-01-01T00:00:%02dZ" % n
            start_run(conn, run, keys, t(0))
            process_reviewed_batch(
                conn, "G", "lease", t(1), t(30),
                lambda ks: {k: [structured_candidate(k)] for k in ks[:1]},
                {k: {"A1"} for k in keys}, snapshot_id="S1", profile_id="P1",
                input_digest="d1", generator_id="gen", reviewer_id="review",
                find_duplicates=lambda c: [], review=lambda c: dict(
                    sideEffect=True, retention=True, conditionInversion=True), clock=lambda: t(2))
            data = page(model, "REQ-1")
            assert data["queue"]["state"] == "available"
            result = data["results"][0]
            assert result["status"] == "needs_review"
            assert result["candidates"][0]["expectedOrigin"] == "approved_spec"
            assert result["candidates"][0]["refutation"]["checks"]["retention"]
            model.snapshot_id = "S2"
            assert page(model, "REQ-1")["queue"]["state"] == "stale"
            assert page(model, "REQ-1")["results"] == []
            model.snapshot_id = "S1"
            row = conn.execute("SELECT output_json FROM exploration_item WHERE status='needs_review'").fetchone()
            output = json.loads(row[0])
            output["inputDigest"] = "old"
            conn.execute("UPDATE exploration_item SET output_json=? WHERE status='needs_review'", (json.dumps(output),))
            assert page(model, "REQ-1")["results"][0]["status"] == "stale"
            output["inputDigest"] = "d1"
            output["records"][0]["independent"]["checks"]["retention"] = False
            conn.execute("UPDATE exploration_item SET output_json=? WHERE status='needs_review'", (json.dumps(output),))
            assert page(model, "REQ-1")["results"][0]["status"] == "blocked"
        finally:
            conn.close()
