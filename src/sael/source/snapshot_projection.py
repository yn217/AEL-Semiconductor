"""Project a validated model into the canonical, rebuildable SQLite index."""
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import sqlite3

import model_loader
import reviews
import snapshot_index
from source_index import version


def _check_cancel(cancel):
    if cancel and cancel():
        raise snapshot_index.IndexBuildError("canceled")


def project(model, cancel=None):
    if model.fatal:
        raise ValueError("Invalid project")

    def items():
        for position, item in enumerate(model.records.items()):
            if position % 128 == 0:
                _check_cancel(cancel)
            yield item

    # Keep only the keys needed for foreign-key filtering. Row payloads are
    # generated when SQLite consumes each table, including large JSON fields.
    artifacts = {key for key, r in items() if r["kind"] == "Artifact" and key in model.sources}
    anchors = {key for key, r in items() if r["kind"] == "Anchor" and r["artifact"] in artifacts}
    obligations = {key for key, r in items() if r["kind"] == "VerificationObligation"
                   and r["requirementId"] in model.records}
    checkpoints = {(key, cp["id"]) for key, r in items() if r["kind"] == "VerificationPattern"
                   for cp in r.get("expected", [])}

    def records():
        for key, record in items():
            path = model.paths.get(key)
            source_path = path.relative_to(model.root).as_posix() if path else "record:" + key
            yield dict(entity_id=key, kind=record["kind"], title=record.get("title", key),
                revision=record.get("revision", 1), content_digest=model_loader.digest(record),
                source_path=source_path, json=json.dumps(record, ensure_ascii=False, separators=(",", ":")))

    def search_rows():
        for key, record in items():
            body = " ".join(str(record[k]) for k in ("statement", "description", "rationale", "condition") if k in record)
            yield dict(entity_id=key, title=record.get("title", key), body=body, identifiers=key)

    def artifact_rows():
        for key, record in items():
            if key in artifacts:
                yield dict(artifact_id=key, path=record["path"], content_hash=model.sources[key].hash,
                           artifact_kind=record["artifactKind"], parse_level="L0")

    def anchor_rows():
        for key, record in items():
            if key not in anchors:
                continue
            resolution = ("resolved" if key in model.resolved else
                          "ambiguous" if key in model.ambiguous_anchors else "missing")
            yield dict(anchor_id=key, artifact_id=record["artifact"], resolution=resolution)

    def span_rows():
        for key, record in items():
            if key not in anchors or key not in model.resolved:
                continue
            span = model.anchor_spans.get(key)
            if span:
                artifact = record["artifact"]
                source = model.sources[artifact]
                start = source.byte_offset(span["startLine"], span["startColumn"])
                end = source.byte_offset(span["endLine"], span["endColumn"])
                if end > start:
                    yield dict(anchor_id=key, ordinal=0, artifact_id=artifact, start_byte=start,
                               end_byte=end, span_json=json.dumps(span, separators=(",", ":")))

    def trace_rows():
        for key in model.valid_traces:
            _check_cancel(cancel)
            record = model.records[key]
            left, right = record["from"], record["to"]
            if left["id"] not in model.records or right["id"] not in model.records:
                continue
            info = reviews.describe(model, record)
            yield dict(trace_id=key, from_id=left["id"], from_field_id=left.get("fieldId"),
                to_id=right["id"], to_field_id=right.get("fieldId"), relation=record["relation"],
                role=record["role"], review_state=info["reviewState"], resolution_state="resolved",
                target_digest=info["targetDigest"])

    def trace_anchor_rows():
        for key in model.valid_traces:
            _check_cancel(cancel)
            record = model.records[key]
            if record["from"]["id"] not in model.records or record["to"]["id"] not in model.records:
                continue
            for ordinal, anchor in enumerate(record.get("anchors", [])):
                if anchor["anchorId"] in anchors:
                    yield dict(trace_id=key, ordinal=ordinal, anchor_id=anchor["anchorId"], role=anchor["role"])

    def obligation_rows():
        for key, record in items():
            if key in obligations:
                yield dict(obligation_id=key, requirement_id=record["requirementId"],
                    acceptance_id=record["acceptanceId"], viewpoint=record["viewpoint"],
                    applicability=record["applicability"])

    def checkpoint_rows():
        for key, record in items():
            if record["kind"] == "VerificationPattern":
                for cp in record.get("expected", []):
                    yield dict(pattern_id=key, checkpoint_id=cp["id"],
                        stimulus_id=cp.get("stimulusRef", ""), expected=cp["expected"])

    def checkpoint_obligations():
        for key, record in items():
            if record["kind"] == "VerificationPattern":
                for cp in record.get("expected", []):
                    for obligation in cp.get("obligationRefs", []):
                        if obligation in obligations:
                            yield dict(pattern_id=key, checkpoint_id=cp["id"], obligation_id=obligation)

    def evidence_rows():
        for key, record in items():
            if record["kind"] != "EvidenceRun" or record.get("profileId") != model.profile:
                continue
            for result in record.get("results", []):
                pair = result["patternId"], result["checkpointId"]
                if pair in checkpoints:
                    yield dict(evidence_id=key, pattern_id=pair[0], checkpoint_id=pair[1],
                        status=result["status"], freshness=getattr(model, "runs", {}).get(key, "blocked"),
                        provenance=record["provenance"], reason=result["reason"])

    def diagnostic_rows():
        seen = set()
        for diagnostic in model.diagnostics:
            _check_cancel(cancel)
            key = model_loader.digest(diagnostic)
            if key in seen:
                continue
            seen.add(key)
            yield dict(diagnostic_id=key, rule_id=diagnostic["ruleId"], severity=diagnostic["severity"],
                entity_id=diagnostic.get("entityId"), artifact_id=diagnostic.get("artifactId"),
                blocking=int(bool(diagnostic.get("blocking"))),
                json=json.dumps(diagnostic, ensure_ascii=False, separators=(",", ":")))

    tables = dict(record=records(), search_fts=search_rows(), artifact=artifact_rows(),
        anchor=anchor_rows(), anchor_span=span_rows(), trace=trace_rows(), trace_anchor=trace_anchor_rows(),
        obligation=obligation_rows(), pattern_checkpoint=checkpoint_rows(),
        checkpoint_obligation=checkpoint_obligations(), evidence_result=evidence_rows(),
        diagnostic=diagnostic_rows())
    snapshot = dict(snapshot_id=model.snapshot_id, project_id=model.config["projectId"],
        revision=model.config.get("revision", "local"), dirty=1, profile_id=model.profile,
        profile_digest=model_loader.digest(model.profiles[model.profile]), parser_version="sael",
        schema_version=1, created_at=datetime.now(timezone.utc).isoformat())
    return snapshot, tables


def verify_inputs(model, cancel=None):
    """Verify the published snapshot's input set and raw bytes before publication."""
    from sael.integration.security_confidentiality import open_checked

    roots = model.config.get("roots", {})
    if "sidecar" in roots:
        sidecar = model_loader.safe_path(model.root, roots["sidecar"])
        discovered = set()

        def fail(error):
            raise error

        for directory, dirs, files in os.walk(sidecar, onerror=fail):
            _check_cancel(cancel)
            base = Path(directory)
            dirs[:] = sorted(d for d in dirs if not model.ignored(base / d))
            for name in dirs:
                model_loader.safe_path(base, name)
            for name in files:
                path = base / name
                if path.suffix.lower() in {".json", ".yaml", ".yml"} and not model.ignored(path):
                    discovered.add(model_loader.safe_child_file(base, name))
        if discovered != set(model.inputs):
            raise ValueError("Project input set changed during indexing")

    def verify_file(job):
        _check_cancel(cancel)
        path, expected, source = job
        digest = hashlib.sha256()
        with open_checked(model.root, path.relative_to(model.root).as_posix()) as stream:
            before = version(os.fstat(stream.fileno()))
            if source:
                source.check(stream)
            while chunk := stream.read(1024 * 1024):
                _check_cancel(cancel)
                digest.update(chunk)
            if source:
                source.check(stream)
            elif version(os.fstat(stream.fileno())) != before or version(path.stat()) != before:
                raise ValueError("Project input changed during indexing")
        if digest.hexdigest() != expected:
            raise ValueError(("Source" if source else "Project input") + " content changed during indexing")

    def jobs():
        for path, expected in getattr(model, "manifest", {}).items():
            yield path, expected, None
        for source in model.sources.values():
            yield source.path, source.hash, source

    # Bound outstanding tasks even for very large sidecar collections.
    pending = jobs()
    with ThreadPoolExecutor(max_workers=4) as workers:
        while batch := list(islice(pending, 128)):
            list(workers.map(verify_file, batch))


def build(model, relative, cancel=None):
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
    snapshot, tables = project(model, cancel)

    snapshot_index.build_index(destination, snapshot, tables, cancel=cancel,
                               before_publish=lambda: verify_inputs(model, cancel))
    return dict(path=relative, snapshotId=model.snapshot_id, records=len(model.records))
