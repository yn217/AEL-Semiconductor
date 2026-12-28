"""Read-only SEC analysis preview over an explicit, versioned JSON bundle.

No specification is inferred from RTL. Generated cases, solver results and
requeue plans remain candidates. This command never approves or publishes.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3

import completion_gate
import condition_combination as conditions
import coverage_metrics
import finding_ledger
import formal_solver
import document_source
import model_loader
import reference_resolution as references
import requeue_scheduler
import semantic_graph as semantic
import sequence_exploration as sequences
import spec_change_plan
import source_coverage_build
import spec_inventory


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf8")).hexdigest()


def registered_documents(root, structures_dir, identity_db, snapshot):
    """Load only current registered source occurrences from the identity ledger."""
    root = Path(root).resolve()
    inventory = spec_inventory.read_inventory_manifest(root)
    if not inventory or inventory["snapshotId"] != snapshot:
        raise ValueError("registered inventory snapshot does not match")
    directory = model_loader.safe_path(root, structures_dir)
    db_path = model_loader.safe_path(root, identity_db)
    db = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
    documents = {}
    try:
        for doc in inventory["documents"]:
            source = model_loader.safe_path(root, doc["relativePath"])
            digest = doc.get("sha256")
            if not digest or document_source.file_hash(source) != digest:
                raise ValueError("source missing or changed: " + doc["documentId"])
            from sael.core.document_structure import existing_manifest_path
            path = model_loader.safe_path(root, str(existing_manifest_path(
                directory, doc["documentId"], doc.get("revisionId"), digest).relative_to(root)))
            structure = json.loads(path.read_text(encoding="utf8"))
            if (structure.get("documentId") != doc["documentId"] or structure.get("revisionId") != doc["revisionId"]
                    or structure.get("source", {}).get("hash") != digest):
                raise ValueError("structure revision mismatch: " + doc["documentId"])
            identities = source_coverage_build.identity_map(db, doc, structure)
            elements = []
            for e in structure["elements"]:
                if e["kind"] in ("DOCUMENT", "TABLE_ROW"):
                    continue
                identity = identities.get(e["localId"])
                if not identity:
                    raise ValueError("unresolved source identity: " + e["localId"])
                text = e.get("text") or ""
                kind = e["kind"].lower()
                label = e.get("label")
                if kind == "section" and not label:
                    match = re.match(r"^(?:第\s*)?(\d+(?:\.\d+)*)(?:\s|章|節|$)", text)
                    label = match.group(1) if match else None
                if kind in ("figure", "table") and not label:
                    caption = e.get("caption") or text
                    match = re.match(r"^(?:図|表)\s*(\d+(?:-\d+)*)", caption)
                    label = match.group(1) if match else None
                elements.append(dict(**identity, kind=kind, label=str(label or e["localId"]), text=text))
            documents[doc["documentId"]] = dict(revisionId=doc["revisionId"], elements=elements)
    finally:
        db.close()
    return documents


def preview(bundle, run_formal=False):
    scope, snapshot, revision = (bundle[k] for k in ("scopeId", "snapshotDigest", "revision"))
    if not all(isinstance(v, str) and v for v in (scope, snapshot, revision)):
        raise ValueError("scopeId, snapshotDigest and revision are required")
    docs = bundle.get("documents", {})
    index = references.build_index(docs)
    edges, scanned = [], []
    constraints = bundle.get("revisionConstraints") or {}
    for did, doc in sorted(docs.items()):
        for element in doc["elements"]:
            occurrence = element["occurrenceId"]
            scanned.append(occurrence)
            for i, mention in enumerate(references.extract_references(element)):
                resolution = references.resolve(mention, did, index, revision_constraint=constraints.get(did),
                                                scope=scope, search_limit=1000)
                eid = "REF-" + _digest([scope, occurrence, i, mention])[:24]
                edges.append(references.make_edge(eid, scope, occurrence, mention, resolution))
    if len(scanned) != len(set(scanned)):
        raise ValueError("duplicate source occurrence")
    reference_report = dict(edges=edges, coverage=references.coverage(edges, source_scan_complete=False))
    start = bundle.get("startOccurrence")
    if start:
        depth = bundle.get("maxReferenceDepth", 4)
        if type(depth) is not int or not 0 <= depth <= 8 or start not in scanned:
            raise ValueError("invalid reference start or depth")
        reference_report["trace"] = references.trace(docs, start, max_depth=depth, scope_id=scope,
                                                    revision_constraints=constraints)
    graph = semantic.build(bundle.get("nodes", []), bundle.get("edges", []))
    obligations = semantic.obligations(graph, [scope], revision)
    graph_run = semantic.run_patterns(graph, obligations, {"maxFindings": 100, "maxSteps": 10000})

    condition_report = None
    if "domains" in bundle:
        domains = bundle["domains"]
        chunk = conditions.exhaustive_chunk(domains, size=100)
        rows = conditions.evaluate_rows(chunk["rows"], bundle.get("requirements", []),
                                        bundle.get("targets", []), bundle.get("constraints", []))
        condition_report = dict(rows=rows, total=str(chunk["total"]), nextCursor=chunk["cursor"]
                                if not chunk["done"] else None, boundedOnly=True,
                                expectedDigest=conditions.expected_set_digest(domains))
    seq = []
    if "sequence" in bundle:
        spec = bundle["sequence"]
        seq = sequences.event_insertion_obligations(spec["stages"], spec["inserts"])
    findings = None
    if "findings" in bundle:
        ledger = finding_ledger.FindingLedger(bundle["findings"].get("scope", {}))
        for candidate in bundle["findings"].get("candidates", []):
            ledger.ingest(candidate, detector="preview")
        findings = dict(candidates=list(ledger.findings.values()), rejected=ledger.rejected,
                        coverage=ledger.coverage())
    formal = []
    for request in bundle.get("formalRequests", []):
        formal.append(formal_solver.solve(request) if run_formal else {"result": "NOT_RUN"})

    # Derived obligations are candidate work, never approved completion.
    remaining = {e["referenceId"] for e in edges if e["reviewState"] != "APPROVED"}
    remaining.update(o["id"] for o in graph_run["obligations"] if o["status"] != "excluded")
    remaining.update(o["id"] for o in seq)
    queue = requeue_scheduler.plan_requeue(scope, revision, sorted(remaining))
    metric = coverage_metrics.metric_snapshot(
        dict(family="COV-012", metricId="reference-review", scopeId=scope, policyRevision=revision,
             expectedSetRef=_digest([e["referenceId"] for e in edges]), aggregationRevision="preview-1"),
        [e["referenceId"] for e in edges],
        [e["referenceId"] for e in edges if e["resolutionState"] == "RESOLVED"],
        [e["referenceId"] for e in edges if e["reviewState"] == "APPROVED"],
        denominator_state="PROVISIONAL", upstream_blockers=["SOURCE_SCAN_NOT_ATTESTED"])
    gate_report = None
    if bundle.get("gatePolicy"):
        gate_input = {"GATE-015": dict(snapshotDigest=snapshot, denominatorState="PROVISIONAL",
            expectedSetRef=metric["expectedSetRef"], expected=[e["referenceId"] for e in edges],
            valid=[e["referenceId"] for e in edges if e["resolutionState"] == "RESOLVED"], approved=[])}
        gate_report = completion_gate.evaluate(bundle["gatePolicy"], gate_input, snapshot)
    change = None
    if bundle.get("change"):
        c = bundle["change"]
        change = spec_change_plan.plan(c["old"], c["new"], c.get("edges", []), c.get("targets", {}),
            graph_complete=False, scope_id=scope, policy_revision=revision)
    return dict(scopeId=scope, snapshotDigest=snapshot, revision=revision, mode="preview",
                references=reference_report, semantic=dict(graph=graph, run=graph_run),
                conditions=condition_report, sequenceObligations=seq, findings=findings,
                formal=formal, referenceMetric=metric, gate=gate_report, requeue=queue,
                change=change, semanticCompletenessProven=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--run-formal", action="store_true", help="run bounded local solver requests")
    parser.add_argument("--project", type=Path, help="load registered source documents instead of bundle documents")
    parser.add_argument("--structures", help="project-relative structure directory")
    parser.add_argument("--identities", help="project-relative identity database")
    args = parser.parse_args()
    if args.bundle.stat().st_size > 32 * 1024 * 1024:
        parser.error("bundle exceeds 32 MiB")
    bundle = json.loads(args.bundle.read_text(encoding="utf8"))
    if args.project:
        if not args.structures or not args.identities:
            parser.error("--project requires --structures and --identities")
        bundle["documents"] = registered_documents(args.project, args.structures, args.identities, bundle["snapshotDigest"])
    print(json.dumps(preview(bundle, args.run_formal), ensure_ascii=False))


if __name__ == "__main__":
    main()
