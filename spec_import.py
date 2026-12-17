"""Preview and publish explicit Markdown requirement headings as draft sidecars."""
import hashlib
import os
from pathlib import Path
import tempfile
import uuid

import model_loader as loader
from project_write_lock import publication_lock
from project_init import anchor, encode, headings, record
from source_index import Changed, open_source


def plan(model, names):
    if not names:
        raise ValueError("Select at least one Markdown file")
    files, entries, problems, seen_paths, seen_ids, hashes = {}, [], [], set(), set(), {}
    roots = [loader.safe_path(model.root, p) for p in model.config["roots"]["specs"]]
    registered = {}
    for artifact in model.by_kind["Artifact"]:
        if artifact["artifactKind"] == "spec":
            if artifact["path"] in registered:
                problems.append("Ambiguous specification artifact: " + artifact["path"])
            registered[artifact["path"]] = artifact
    for name in names:
        path = loader.safe_path(model.root, name)
        if (not path.is_file() or path.suffix.lower() not in {".md", ".markdown"}
                or model.ignored(path) or not any(path.is_relative_to(root) for root in roots)):
            raise ValueError("Specification must be a Markdown file in a configured specs root: " + name)
        relative = path.relative_to(model.root).as_posix()
        if relative in seen_paths:
            raise ValueError("Duplicate specification path: " + relative)
        seen_paths.add(relative)
        source = open_source(path)
        hashes[relative] = source.hash
        art = registered.get(relative)
        if art is None:
            suffix = hashlib.sha256(relative.encode()).hexdigest()[:20].upper()
            art = record("Artifact", "ART-SPEC-" + suffix, artifactKind="spec", path=relative,
                         profiles=[model.profile], contentHash=source.hash, title=relative)
            if art["id"] in model.records:
                problems.append("Artifact ID already exists: " + art["id"])
            files[art["id"]] = art
        elif model.profile not in art.get("profiles", []):
            problems.append("Artifact outside profile: " + art["id"])
        for rid, title, first, last in headings(path):
            if rid in seen_ids:
                problems.append("Duplicate requirement ID: " + rid)
                continue
            seen_ids.add(rid)
            existing = model.records.get(rid)
            if existing:
                if existing.get("kind") != "Requirement":
                    problems.append("ID belongs to another record: " + rid)
                    continue
                anchors = [model.records.get(a, {}) for a in existing.get("sourceAnchors", [])]
                same_file = [a for a in anchors if a.get("artifact") == art["id"]]
                candidate, _ = anchor("ANC-IMPORT-" + rid, dict(art, contentHash=source.hash), source, first, last)
                old_hashes = [a.get("locator", {}).get("textHash") for a in same_file]
                state = ("unchanged" if candidate["locator"]["textHash"] in old_hashes else
                         "changed" if same_file else "conflict")
                entries.append(dict(id=rid, path=relative, first=first, last=last, state=state))
                if state == "conflict":
                    problems.append("Requirement ID belongs to another source: " + rid)
                continue
            aid = "ANC-IMPORT-" + rid
            if aid in model.records or aid in files:
                problems.append("Anchor ID already exists: " + aid)
                continue
            obj, quote = anchor(aid, dict(art, contentHash=source.hash), source, first, last)
            req = record("Requirement", rid, title=title, statement=quote,
                         authority="source_document", parent=None, verificationScope="leaf",
                         sourceAnchors=[aid], applicability=dict(profiles=[model.profile], condition="TBD"),
                         requiredRelations=["implemented_by", "verified_by"],
                         acceptance=[dict(id="AC-01", condition="TBD", expected=quote, timing="TBD",
                                          observables=["TBD"], exceptions=["TBD"])])
            files[aid], files[rid] = obj, req
            entries.append(dict(id=rid, path=relative, first=first, last=last, state="new"))
        if open_source(path).hash != source.hash:
            raise ValueError("Source changed during import: " + relative)
    report = dict(snapshotId=model.snapshot_id, profileId=model.profile, entries=entries,
                  problems=problems, planned=list(files), sourceHashes=hashes)
    report["planDigest"] = loader.digest(report)
    return report, files


def apply(model, names, expected_snapshot, expected_plan):
    # CLI and workbench processes share this lock. Revalidation and the
    # atomic directory publication must both occur while it is held.
    with publication_lock(model.root):
        return _apply_locked(model, names, expected_snapshot, expected_plan)


def _apply_locked(model, names, expected_snapshot, expected_plan):
    if model.snapshot_id != expected_snapshot or model.fatal:
        raise ValueError("Snapshot changed or project is invalid")
    report, records = plan(model, names)
    if report["planDigest"] != expected_plan:
        raise ValueError("Import preview changed; preview again")
    if report["problems"]:
        raise ValueError("Import conflicts: " + "; ".join(report["problems"]))
    if not records:
        return report
    sidecar = loader.safe_path(model.root, model.config["roots"]["sidecar"])
    folder = loader.safe_path(sidecar, "imports")
    if model.ignored(folder):
        raise ValueError("Import destination is ignored")
    folder.mkdir(exist_ok=True)
    destination = loader.safe_path(folder, uuid.uuid4().hex)
    with tempfile.TemporaryDirectory(dir=sidecar.parent, prefix=".sael-import-") as tmp:
        stage = Path(tmp) / "records"
        stage.mkdir()
        for rid, obj in records.items():
            (stage / (rid + ".json")).write_bytes(encode(obj))
        # Recheck authoritative inputs immediately before publishing.
        current = loader.load(model.root, model.profile, previous=model, verify=True)
        if current.snapshot_id != expected_snapshot:
            raise Changed("Project changed during import")
        checked_report, checked = plan(current, names)
        if checked_report["planDigest"] != expected_plan or checked != records:
            raise Changed("Specification changed during import")
        os.rename(stage, destination)
    return report
