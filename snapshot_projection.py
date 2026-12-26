"""Project a validated model into the canonical, rebuildable SQLite index."""
from datetime import datetime, timezone
from contextlib import closing
import json
import sqlite3

import model_loader
import reviews
import snapshot_index
from source_index import version


def project(model):
    if model.fatal:
        raise ValueError("Invalid project")
    records = []
    tables = {name: [] for name in ("record", "artifact", "anchor", "anchor_span", "trace",
                                   "trace_anchor", "pattern_checkpoint", "obligation",
                                   "checkpoint_obligation", "evidence_result", "diagnostic", "search_fts")}
    for key, record in model.records.items():
        path = model.paths.get(key)
        source_path = path.relative_to(model.root).as_posix() if path else "record:" + key
        title = record.get("title", key)
        tables["record"].append(dict(entity_id=key, kind=record["kind"], title=title,
            revision=record.get("revision", 1), content_digest=model_loader.digest(record),
            source_path=source_path, json=json.dumps(record, ensure_ascii=False, separators=(",", ":"))))
        body = " ".join(str(record[k]) for k in ("statement", "description", "rationale", "condition") if k in record)
        tables["search_fts"].append(dict(entity_id=key, title=title, body=body, identifiers=key))
    artifacts = set()
    for key, record in model.records.items():
        if record["kind"] != "Artifact" or key not in model.sources:
            continue
        source = model.sources[key]
        artifacts.add(key)
        tables["artifact"].append(dict(artifact_id=key, path=record["path"], content_hash=source.hash,
                                       artifact_kind=record["artifactKind"], parse_level="L0"))
    anchors = set()
    for key, record in model.records.items():
        if record["kind"] != "Anchor" or record["artifact"] not in artifacts:
            continue
        artifact = record["artifact"]
        resolution = ("resolved" if key in model.resolved else
                      "ambiguous" if key in model.ambiguous_anchors else "missing")
        tables["anchor"].append(dict(anchor_id=key, artifact_id=artifact, resolution=resolution))
        anchors.add(key)
        if resolution == "resolved":
            span = model.anchor_spans.get(key)
            if span:
                source = model.sources[artifact]
                start = source.byte_offset(span["startLine"], span["startColumn"])
                end = source.byte_offset(span["endLine"], span["endColumn"])
                if end > start:
                    tables["anchor_span"].append(dict(anchor_id=key, ordinal=0, artifact_id=artifact,
                        start_byte=start, end_byte=end, span_json=json.dumps(span, separators=(",", ":"))))
    for key in model.valid_traces:
        record = model.records[key]
        left, right = record["from"], record["to"]
        if left["id"] not in model.records or right["id"] not in model.records:
            continue
        info = reviews.describe(model, record)
        tables["trace"].append(dict(trace_id=key, from_id=left["id"], from_field_id=left.get("fieldId"),
            to_id=right["id"], to_field_id=right.get("fieldId"), relation=record["relation"],
            role=record["role"], review_state=info["reviewState"], resolution_state="resolved",
            target_digest=info["targetDigest"]))
        for ordinal, anchor in enumerate(record.get("anchors", [])):
            if anchor["anchorId"] in anchors:
                tables["trace_anchor"].append(dict(trace_id=key, ordinal=ordinal,
                    anchor_id=anchor["anchorId"], role=anchor["role"]))
    obligations = set()
    for key, record in model.records.items():
        if record["kind"] == "VerificationObligation" and record["requirementId"] in model.records:
            obligations.add(key)
            tables["obligation"].append(dict(obligation_id=key, requirement_id=record["requirementId"],
                acceptance_id=record["acceptanceId"], viewpoint=record["viewpoint"],
                applicability=record["applicability"]))
    checkpoints = set()
    for key, record in model.records.items():
        if record["kind"] != "VerificationPattern":
            continue
        for checkpoint in record.get("expected", []):
            checkpoints.add((key, checkpoint["id"]))
            tables["pattern_checkpoint"].append(dict(pattern_id=key, checkpoint_id=checkpoint["id"],
                stimulus_id=checkpoint.get("stimulusRef", ""), expected=checkpoint["expected"]))
            for obligation in checkpoint.get("obligationRefs", []):
                if obligation in obligations:
                    tables["checkpoint_obligation"].append(dict(pattern_id=key,
                        checkpoint_id=checkpoint["id"], obligation_id=obligation))
    for key, record in model.records.items():
        if record["kind"] != "EvidenceRun" or record.get("profileId") != model.profile:
            continue
        for result in record.get("results", []):
            pair = result["patternId"], result["checkpointId"]
            if pair in checkpoints:
                tables["evidence_result"].append(dict(evidence_id=key, pattern_id=pair[0], checkpoint_id=pair[1],
                    status=result["status"], freshness=getattr(model, "runs", {}).get(key, "blocked"),
                    provenance=record["provenance"], reason=result["reason"]))
    seen_diagnostics = set()
    for diagnostic in model.diagnostics:
        diagnostic_id = model_loader.digest(diagnostic)
        if diagnostic_id in seen_diagnostics:
            continue
        seen_diagnostics.add(diagnostic_id)
        tables["diagnostic"].append(dict(diagnostic_id=diagnostic_id,
            rule_id=diagnostic["ruleId"], severity=diagnostic["severity"],
            entity_id=diagnostic.get("entityId"), artifact_id=diagnostic.get("artifactId"),
            blocking=int(bool(diagnostic.get("blocking"))),
            json=json.dumps(diagnostic, ensure_ascii=False, separators=(",", ":"))))
    snapshot = dict(snapshot_id=model.snapshot_id, project_id=model.config["projectId"],
        revision=model.config.get("revision", "local"), dirty=1, profile_id=model.profile,
        profile_digest=model_loader.digest(model.profiles[model.profile]), parser_version="sael",
        schema_version=1, created_at=datetime.now(timezone.utc).isoformat())
    return snapshot, tables


def build(model, relative):
    destination = model_loader.safe_path(model.root, relative)
    if destination.exists():
        try:
            with closing(sqlite3.connect(destination.as_uri() + "?mode=ro", uri=True)) as db:
                row = db.execute("SELECT project_id FROM snapshot").fetchone()
                version_number = db.execute("PRAGMA user_version").fetchone()[0]
            if not row or row[0] != model.config["projectId"] or version_number not in (1, 2):
                raise ValueError("Destination is not an index for this project")
        except sqlite3.Error as exc:
            raise ValueError("Destination is not a readable snapshot index") from exc
    destination.parent.mkdir(parents=True, exist_ok=True)
    snapshot, tables = project(model)

    def verify():
        for path, entry in model.inputs.items():
            if version(path.stat()) != entry[0]:
                raise ValueError("Project input changed during indexing")
        for source in model.sources.values():
            with source.path.open("rb") as stream:
                source.check(stream)

    snapshot_index.build_index(destination, snapshot, tables, before_publish=verify)
    return dict(path=relative, snapshotId=model.snapshot_id, records=len(tables["record"]))
