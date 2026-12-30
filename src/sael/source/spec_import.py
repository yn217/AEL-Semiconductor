"""Preview and publish explicit Markdown requirement headings as draft sidecars."""
import hashlib
import os
from pathlib import Path
import tempfile
import uuid

import model_loader as loader
from project_write_lock import publication_lock
from project_init import anchor, encode, headings, record
from source_index import Changed, PAGE, open_source
from sael.integration.security_confidentiality import open_checked


def checked_headings(root, relative, source):
    """Scan the same verified file identity used to prepare the import."""
    with open_checked(root, relative) as stream:
        source.check(stream)
        yield from headings(root / relative, stream=stream)
        source.check(stream)


def import_parts(rid, artifact, source, first, last):
    """Keep each anchor within the range contract while preserving the paragraph."""
    parts, size = [], 0
    for start in range(first, last + 1, PAGE):
        if len(parts) >= 1024:
            raise ValueError("Requirement exceeds 1024 source ranges")
        aid = "ANC-IMPORT-" + rid + (f"-PART-{len(parts)+1:03}" if parts else "")
        obj, quote = anchor(aid, artifact, source, start, min(last, start + PAGE - 1))
        size += len(quote.encode("utf8")) + 1
        if size > 256 * 1024:
            raise ValueError("Requirement text exceeds 256 KiB; split the source paragraph")
        parts.append((obj, quote))
    return parts


def plan(model, names, *, collect_records=True):
    """Plan an import; preview callers can retain IDs without retaining source text.

    Validation, conflict detection and the plan digest are identical in both
    modes. Publication still builds and rechecks the full records under lock.
    """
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
        with open_checked(model.root, relative) as stream:
            source = open_source(path)
            source.check(stream)
        hashes[relative] = source.hash
        art = registered.get(relative)
        if art is None:
            suffix = hashlib.sha256(relative.encode()).hexdigest()[:20].upper()
            art = record("Artifact", "ART-SPEC-" + suffix, artifactKind="spec", path=relative,
                         profiles=[model.profile], contentHash=source.hash, title=relative)
            if art["id"] in model.records:
                problems.append("Artifact ID already exists: " + art["id"])
            files[art["id"]] = art if collect_records else None
        elif model.profile not in art.get("profiles", []):
            problems.append("Artifact outside profile: " + art["id"])
        for rid, title, first, last in checked_headings(model.root, relative, source):
            if rid in seen_ids:
                problems.append("Duplicate requirement ID: " + rid)
                continue
            seen_ids.add(rid)
            try:
                parts = import_parts(rid, dict(art, contentHash=source.hash), source, first, last)
            except ValueError as error:
                problems.append(rid + ": " + str(error))
                continue
            existing = model.records.get(rid)
            if existing:
                if existing.get("kind") != "Requirement":
                    problems.append("ID belongs to another record: " + rid)
                    continue
                anchors = [model.records.get(a, {}) for a in existing.get("sourceAnchors", [])]
                same_file = [a for a in anchors if a.get("artifact") == art["id"]]
                old_hashes = [a.get("locator", {}).get("textHash") for a in same_file]
                new_hashes = [obj["locator"]["textHash"] for obj, _ in parts]
                state = ("unchanged" if old_hashes == new_hashes else
                         "changed" if same_file else "conflict")
                entries.append(dict(id=rid, path=relative, first=first, last=last, state=state,
                                    rangeCount=len(parts)))
                if state == "conflict":
                    problems.append("Requirement ID belongs to another source: " + rid)
                continue
            collisions = [obj["id"] for obj, _ in parts if obj["id"] in model.records or obj["id"] in files]
            if collisions:
                problems.extend("Anchor ID already exists: " + aid for aid in collisions)
                continue
            quote = "\n".join(text for _, text in parts)
            aids = [obj["id"] for obj, _ in parts]
            req = record("Requirement", rid, title=title, statement=quote,
                         authority="source_document", parent=None, verificationScope="leaf",
                         sourceAnchors=aids, applicability=dict(profiles=[model.profile], condition="TBD"),
                         requiredRelations=["implemented_by", "verified_by"],
                         acceptance=[dict(id="AC-01", condition="TBD", expected=quote, timing="TBD",
                                          observables=["TBD"], exceptions=["TBD"])])
            try:
                encode(req)
            except ValueError as error:
                problems.append(rid + ": " + str(error))
                continue
            for obj, _ in parts:
                files[obj["id"]] = obj if collect_records else None
            files[rid] = req if collect_records else None
            entries.append(dict(id=rid, path=relative, first=first, last=last, state="new", rangeCount=len(parts)))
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
