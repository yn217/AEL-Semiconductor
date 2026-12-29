"""Read version-pinned RTL and verification links without asserting execution."""
import hashlib

import evidence
from sael.server.api_read import View
from sael.verification.async_fifo_workbench import _source, _span, receipt_bytes


def inspect_links(model, patterns, required_relations):
    if model.profile != "default" or model.fatal or any(d["blocking"] for d in model.diagnostics):
        raise ValueError("A valid default-profile snapshot is required")
    inputs = evidence.input_digests(model)
    view = View(model)
    rows = []
    try:
        for requirement, expected in patterns.items():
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
            if not set(expected) <= {link["targetId"] for link in links}:
                raise ValueError("Missing pattern trace: " + requirement)
            if any(not sources[relation] for relation in required_relations[requirement]):
                raise ValueError("Missing linked source: " + requirement)
            rows.append(dict(requirementId=requirement, patternIds=list(expected), scope="source links only",
                             links=[dict(id=l["id"], targetId=l["targetId"], spans=l["spans"]) for l in links]))
    finally:
        view.db.close()
    return dict(profileId=model.profile, inputs=inputs,
                inputIdentity=hashlib.sha256(receipt_bytes(inputs)).hexdigest(), rows=rows,
                limitations=["Source links only", "No simulation or behavioral proof"])


def manifest(model, receipt, inspect, artifact_id, run_id, started_at, ended_at, title, tool):
    current = inspect(model)
    if receipt_bytes(current) != receipt_bytes(receipt):
        raise ValueError("Receipt does not match current inspected inputs")
    artifact, source = model.records.get(artifact_id, {}), model.sources.get(artifact_id)
    digest = hashlib.sha256(receipt_bytes(receipt)).hexdigest()
    if (artifact.get("artifactKind") != "log" or source is None or artifact_id in model.stale
            or source.hash != digest or model.profile not in artifact.get("profiles", [])):
        raise ValueError("Register the exact receipt bytes as a current profile log first")
    patterns = sorted({p for row in current["rows"] for p in row["patternIds"]})
    return dict(schemaVersion=1, kind="EvidenceRun", id="EV-" + run_id, runId=run_id, revision=1,
                title=title, owner="fixture", lifecycle="draft", profileId=model.profile,
                tool=dict(name=tool, version="1"), seed=None, startedAt=started_at, endedAt=ended_at,
                provenance="real", artifacts=[artifact_id],
                inputs=dict(current["inputs"], commandDigest=hashlib.sha256(b"[]").hexdigest()),
                results=[dict(patternId=p, checkpointId="CP-01", artifactId=artifact_id, status="inconclusive",
                              reason="Source links inspected; behavioral simulation not run") for p in patterns])
