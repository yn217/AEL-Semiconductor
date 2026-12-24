"""Isolated simulated evidence states for browser inspection."""
import hashlib
import json
from pathlib import Path
import evidence
import model_loader


def status_model(project, folder):
    log = project / "verif/ui-fixture.log"
    log.write_text("Simulated UI status fixture. No EDA was run.\n", encoding="utf8")
    artifact = dict(schemaVersion=1, kind="Artifact", id="ART-UI-FIXTURE",
        title="Simulated UI fixture", revision=1, lifecycle="draft", owner="test",
        artifactKind="log", path="verif/ui-fixture.log",
        contentHash=hashlib.sha256(log.read_bytes()).hexdigest(), profiles=["default"])
    (project / ".sael/artifacts/ART-UI-FIXTURE.json").write_text(json.dumps(artifact), "utf8")
    initial = model_loader.load(project)
    inputs = dict(evidence.input_digests(initial), commandDigest="0" * 64)
    for label, pattern, status, stale in (
        ("FAIL", "VP-FIFO-003-01", "fail", False),
        ("STALE", "VP-FIFO-001-01", "pass", True),
    ):
        run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-UI-" + label,
            revision=1, lifecycle="draft", owner="test", title="Simulated " + label,
            runId="ui-fixture-" + label, profileId="default",
            tool=dict(name="UI fixture simulator", version="1"), seed=1,
            startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z",
            provenance="imported", artifacts=["ART-UI-FIXTURE"],
            results=[dict(patternId=pattern, checkpointId="CP-01",
                artifactId="ART-UI-FIXTURE", status=status, reason="Simulated UI test")],
            inputs=dict(inputs, **({"rtlDigest": "1" * 64} if stale else {})))
        path = Path(folder) / (label + ".json")
        path.write_text(json.dumps(run), "utf8")
        evidence.import_manifest(model_loader.load(project), path, False)
    model = model_loader.load(project, full=True)
    assert model.runs["EV-UI-FAIL"] == "current"
    assert model.runs["EV-UI-STALE"] == "stale"
    # Simulate an omitted obligation in the in-memory UI fixture.
    missing = next(x for x in model.by_kind["VerificationObligation"]
                   if x["requirementId"] not in {"REQ-FIFO-003-A", "REQ-FIFO-001"}
                   and model.records[x["requirementId"]]["verificationScope"] == "leaf")
    removed = [x for x in model.by_kind["VerificationObligation"]
               if (x["requirementId"], x["acceptanceId"]) ==
                  (missing["requirementId"], missing["acceptanceId"])]
    for item in removed:
        model.records.pop(item["id"])
        model.by_kind["VerificationObligation"].remove(item)
    return model
