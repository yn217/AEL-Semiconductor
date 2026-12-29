"""Version-pinned structural inspection for the AXI write arbiter fixture.

Inspection never runs a simulator or establishes protocol compliance.
"""
import hashlib

import evidence
from sael.server.api_read import View
from sael.verification.async_fifo_workbench import _source, _span, receipt_bytes


PATTERNS = {
    "REQ-AWA-001": ("VP-AWA-01",),
    "REQ-AWA-002": ("VP-AWA-02",),
    "REQ-AWA-003": ("VP-AWA-03", "VP-AWA-04"),
    "REQ-AWA-004": ("VP-AWA-05", "VP-AWA-09", "VP-AWA-10"),
    "REQ-AWA-005": ("VP-AWA-06", "VP-AWA-07"),
    "REQ-AWA-006": ("VP-AWA-07",),
    "REQ-AWA-007": ("VP-AWA-08",),
}


def inspect_arbiter(model):
    if model.profile != "default" or model.fatal or any(d["blocking"] for d in model.diagnostics):
        raise ValueError("A valid default-profile snapshot is required")
    inputs = evidence.input_digests(model)
    view = View(model)
    rows = []
    try:
        for requirement, patterns in PATTERNS.items():
            if requirement not in view.records:
                raise ValueError("Missing requirement: " + requirement)
            links, sources = [], {"implemented_by": [], "verified_by": []}
            for trace in view.outgoing.get(requirement, []):
                link = view._link(trace, False, [])
                if link["relation"] not in sources:
                    continue
                if link["resolutionState"] != "resolved":
                    raise ValueError("Unresolved trace: " + link["id"])
                links.append(link)
                for span in link["spans"]:
                    if "span" in span:
                        sources[link["relation"]].append(_span(_source(model, span["artifactId"]), span["span"]))
            if not set(patterns) <= {link["targetId"] for link in links}:
                raise ValueError("Missing pattern trace: " + requirement)
            if not all(sources.values()):
                raise ValueError("Missing linked RTL or SVA: " + requirement)
            rows.append(dict(requirementId=requirement, patternIds=list(patterns), scope="source links only",
                             links=[dict(id=l["id"], targetId=l["targetId"], spans=l["spans"]) for l in links]))
    finally:
        view.db.close()
    return dict(profileId=model.profile, inputs=inputs,
                inputIdentity=hashlib.sha256(receipt_bytes(inputs)).hexdigest(), rows=rows,
                limitations=["Source links only", "No simulation, fairness proof or AXI compliance assessment"])


def evidence_manifest(model, receipt, artifact_id, run_id, started_at, ended_at):
    current = inspect_arbiter(model)
    if receipt_bytes(current) != receipt_bytes(receipt):
        raise ValueError("Receipt does not match current inspected inputs")
    artifact, source = model.records.get(artifact_id, {}), model.sources.get(artifact_id)
    digest = hashlib.sha256(receipt_bytes(receipt)).hexdigest()
    if (artifact.get("artifactKind") != "log" or source is None or artifact_id in model.stale
            or source.hash != digest or model.profile not in artifact.get("profiles", [])):
        raise ValueError("Register the exact receipt bytes as a current profile log first")
    patterns = sorted({p for row in current["rows"] for p in row["patternIds"]})
    return dict(schemaVersion=1, kind="EvidenceRun", id="EV-" + run_id, runId=run_id, revision=1,
                title="AXI write arbiter source inspection", owner="fixture", lifecycle="draft",
                profileId=model.profile, tool=dict(name="axi-arbiter-source-inspection", version="1"),
                seed=None, startedAt=started_at, endedAt=ended_at, provenance="real", artifacts=[artifact_id],
                inputs=dict(current["inputs"], commandDigest=hashlib.sha256(b"[]").hexdigest()),
                results=[dict(patternId=p, checkpointId="CP-01", artifactId=artifact_id, status="inconclusive",
                              reason="Source links inspected; behavioral simulation not run") for p in patterns])


def main():
    import argparse
    import sys
    import model_loader
    parser = argparse.ArgumentParser(description="Inspect linked AXI arbiter sources")
    parser.add_argument("--project", required=True)
    parser.add_argument("--profile", default="default")
    args = parser.parse_args()
    sys.stdout.buffer.write(receipt_bytes(inspect_arbiter(model_loader.load(args.project, args.profile))))


if __name__ == "__main__":
    main()
