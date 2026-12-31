"""Register local RTL sources as draft artifacts without modifying source or profile."""
import hashlib
import os
from pathlib import Path
import re
import tempfile
import uuid

import model_loader as loader
from project_init import encode, record
from project_write_lock import publication_lock
from source_index import Changed, open_source
from sael.integration.security_confidentiality import open_checked


def protected_source(root, relative):
    # Scan in bounded chunks, preserving overlap across chunk boundaries.
    pattern = re.compile(rb'`pragma\s+protect|\b(?:begin_protected|begin_protect)\b', re.I)
    tail = b''
    with open_checked(root, relative) as stream:
        while chunk := stream.read(65536):
            data = tail + chunk
            if pattern.search(data):
                return True
            tail = data[-128:]
    return False


def plan(model, names):
    if not 1 <= len(names) <= 32:
        raise ValueError("Select 1 to 32 RTL files")
    roots = [loader.safe_path(model.root, p) for p in model.config["roots"]["rtl"]]
    registered = {}
    for artifact in model.by_kind["Artifact"]:
        registered.setdefault(artifact["path"], []).append(artifact)
    entries, problems, records, seen = [], [], {}, set()
    sources = {}
    ordered = set(model.profile_config.get("orderedSources", [])) if hasattr(model, "profile_config") else set()
    # The active profile is identified by its ID in the project configuration.
    for profile in model.config.get("profiles", []):
        if profile["id"] == model.profile:
            ordered = set(profile.get("orderedSources", []))
    for name in names:
        path = loader.safe_path(model.root, name)
        if (not path.is_file() or path.suffix.lower() not in {".sv", ".v", ".svh", ".vh"}
                or model.ignored(path) or not any(path.is_relative_to(root) for root in roots)):
            raise ValueError("RTL must be a Verilog file in a configured RTL root: " + name)
        relative = path.relative_to(model.root).as_posix()
        if relative in seen:
            raise ValueError("Duplicate RTL path: " + relative)
        seen.add(relative)
        source = open_source(path)
        with open_checked(model.root, relative) as stream:
            source.check(stream)
        sources[relative] = source.hash
        encrypted = protected_source(model.root, relative)
        existing = registered.get(relative, [])
        state, artifact_id = "new", None
        if len(existing) > 1 or existing and existing[0]["artifactKind"] != "rtl":
            state = "conflict"
            problems.append("Ambiguous artifact: " + relative)
        elif existing:
            artifact_id = existing[0]["id"]
            state = "registered"
            if existing[0].get("contentHash") != source.hash or model.profile not in existing[0].get("profiles", []):
                state = "conflict"
                problems.append("Registered artifact needs review: " + relative)
        else:
            artifact_id = "ART-RTL-" + hashlib.sha256(relative.encode()).hexdigest()[:20].upper()
            if artifact_id in model.records:
                state = "conflict"
                problems.append("Artifact ID already exists: " + artifact_id)
            else:
                records[artifact_id] = record("Artifact", artifact_id, artifactKind="rtl", path=relative,
                    profiles=[model.profile], contentHash=source.hash, title=relative)
        entries.append(dict(path=relative, id=artifact_id, state=state, protected=encrypted,
                            inProfileSources=relative in ordered))
        if open_source(path).hash != source.hash:
            raise Changed("RTL changed during preview: " + relative)
    report = dict(snapshotId=model.snapshot_id, profileId=model.profile, entries=entries,
                  problems=problems, planned=list(records), sourceHashes=sources)
    report["planDigest"] = loader.digest(report)
    return report, records


def apply(model, names, expected_snapshot, expected_plan):
    with publication_lock(model.root):
        if model.snapshot_id != expected_snapshot or model.fatal:
            raise Changed("Snapshot changed or project is invalid")
        report, records = plan(model, names)
        if report["planDigest"] != expected_plan or report["problems"]:
            raise Changed("RTL import preview changed or has conflicts")
        if not records:
            return report
        sidecar = loader.safe_path(model.root, model.config["roots"]["sidecar"])
        folder = loader.safe_path(sidecar, "imports")
        if model.ignored(folder):
            raise ValueError("Import destination is ignored")
        folder.mkdir(exist_ok=True)
        destination = loader.safe_path(folder, uuid.uuid4().hex)
        with tempfile.TemporaryDirectory(dir=sidecar.parent, prefix=".sael-rtl-import-") as tmp:
            stage = Path(tmp) / "records"
            stage.mkdir()
            for rid, obj in records.items():
                (stage / (rid + ".json")).write_bytes(encode(obj))
            current = loader.load(model.root, model.profile, previous=model, verify=True)
            if current.snapshot_id != expected_snapshot:
                raise Changed("Project changed during RTL import")
            checked, checked_records = plan(current, names)
            if checked != report or checked_records != records:
                raise Changed("RTL changed during import")
            os.rename(stage, destination)
        return report
