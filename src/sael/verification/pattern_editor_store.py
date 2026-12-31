"""Versioned local PatternEditor drafts. Canonical patterns and evidence are never modified."""
from contextlib import closing
from datetime import datetime, timezone
import json
import re
import sqlite3

from sael.source.model_loader import safe_path
from sael.verification import pattern_drafts


class DraftConflict(ValueError):
    pass


def _path(root):
    for suffix in ("", "-journal", "-wal", "-shm"):
        safe_path(root, ".sael-workbench/pattern-editor.sqlite" + suffix)
    return safe_path(root, ".sael-workbench/pattern-editor.sqlite")


def _base(model, body):
    if body.get("snapshotId") != model.snapshot_id or body.get("profileId") != model.profile:
        raise DraftConflict("Snapshot or profile changed")
    base = model.records.get(body.get("patternId"), {})
    if base.get("kind") != "VerificationPattern" or model.profile not in base.get("profiles", []):
        raise DraftConflict("Pattern is unavailable in this profile")
    if type(body.get("expectedRevision")) is not int or body["expectedRevision"] != base["revision"]:
        raise DraftConflict("Pattern revision changed")
    return base


def row_reference_index(model, pattern_id):
    """Index canonical row references, including immutable historical evidence."""
    refs = {}
    for trace in model.by_kind.get("Trace", []):
        for side in ("from", "to"):
            endpoint = trace.get(side, {})
            if endpoint.get("id") == pattern_id and endpoint.get("fieldId"):
                refs.setdefault(endpoint["fieldId"], set()).add(("Trace", trace["id"]))
    for run in model.by_kind.get("EvidenceRun", []):
        for result in run.get("results", []):
            if result.get("patternId") == pattern_id and result.get("checkpointId"):
                refs.setdefault(result["checkpointId"], set()).add(("EvidenceRun", run["id"]))
    return {key: sorted(value) for key, value in refs.items()}


def _inspect(model, base, body):
    pattern = body["pattern"]
    if not isinstance(pattern, dict) or any(pattern.get(k) != v for k, v in base.items()
                                          if k not in ("stimulus", "expected")):
        raise ValueError("Only stimulus and checkpoint rows may be edited")
    if set(pattern) != set(base):
        raise ValueError("Unexpected pattern fields")
    ids = set()
    references = row_reference_index(model, base["id"])
    for kind, prefix in (("stimulus", "ST"), ("expected", "CP")):
        rows = pattern.get(kind)
        if not isinstance(rows, list) or len(rows) > 2000:
            raise ValueError("Invalid rows")
        old_ids = {r["id"] for r in base[kind]}
        removed = old_ids - {r.get("id") for r in rows if isinstance(r, dict)}
        for rid in sorted(removed):
            refs = references.get(rid, [])
            if refs:
                raise ValueError("Referenced rows cannot be removed: " +
                                 ", ".join(kind + ": " + ref for kind, ref in refs))
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                raise ValueError("Invalid row")
            rid = row["id"]
            if rid in ids or (rid not in old_ids and not re.fullmatch(prefix + r"-[0-9]{1,12}", rid)):
                raise ValueError("Duplicate or invalid row ID")
            ids.add(rid)
            allowed = ({"id", "event", "action", "repeat"} if kind == "stimulus" else
                       {"id", "stimulusRef", "timing", "expected", "observables", "obligationRefs"})
            if not set(row) <= allowed:
                raise ValueError("Unexpected row fields")
            for key in (("event", "action") if kind == "stimulus" else ("stimulusRef", "timing")):
                if not isinstance(row.get(key), str):
                    raise ValueError("Invalid row text")
            if kind == "stimulus" and (type(row.get("repeat")) is not int or row["repeat"] < 1):
                raise ValueError("Invalid repeat")
            if kind == "expected":
                if row.get("expected") is not None and not isinstance(row["expected"], str):
                    raise ValueError("Invalid expected value")
                for key in ("observables", "obligationRefs"):
                    if not isinstance(row.get(key), list) or not all(isinstance(v, str) and v for v in row[key]):
                        raise ValueError("Invalid checkpoint references")
    origin = body["origin"]
    if origin is not None:
        if not isinstance(origin, dict) or not set(origin) <= {"caseId", "expectationId", "sourceRefs"}:
            raise ValueError("Invalid origin")
        for key in ("caseId", "expectationId"):
            if key in origin and (not isinstance(origin[key], str) or not origin[key]):
                raise ValueError("Invalid case origin")
        refs = origin.get("sourceRefs", [])
        if not isinstance(refs, list) or any(model.records.get(r, {}).get("kind") != "Anchor" for r in refs):
            raise ValueError("Unresolved source anchor")
    tbd, typed = body["tbd"], body["typedFields"]
    if not isinstance(tbd, dict) or not isinstance(typed, dict):
        raise ValueError("Invalid draft annotations")
    checkpoints = {r["id"] for r in pattern["expected"]}
    if any(k not in checkpoints or v != ["expected"] for k, v in tbd.items()):
        raise ValueError("Invalid TBD annotation")
    for name, value in typed.items():
        if name not in ("reset", "domain", "sample", "post") or not isinstance(value, dict):
            raise ValueError("Invalid typed field")
        if not ((value.get("mode") == "free" and isinstance(value.get("value"), str)) or
                (value.get("mode") == "typed" and isinstance(value.get("value"), dict))):
            raise ValueError("Invalid typed field value")
    obligations = {r["id"]: r for r in model.by_kind.get("VerificationObligation", [])}
    requirements = {r["id"] for r in model.by_kind.get("Requirement", [])}
    draft = dict(pattern=pattern, expectedRevision=base["revision"])
    diagnostics = pattern_drafts.validate(draft, base["revision"], obligations, requirements)
    for cp in pattern["expected"]:
        value = cp.get("expected")
        if (cp["id"] in tbd or value is None or
                isinstance(value, str) and value.strip().casefold() in ("", "tbd", "tbc", "todo", "未定", "未確定")):
            diagnostics.append(dict(ruleId="EXPECTED-TBD", message=cp["id"]))
    return diagnostics


def process(model, body):
    action = body.get("action")
    common = {"action", "snapshotId", "profileId", "patternId", "expectedRevision"}
    fields = {"storeRevision", "pattern", "origin", "tbd", "typedFields"}
    if action not in ("load", "preview", "save", "rebase") or set(body) != (common if action == "load" else common | fields):
        raise ValueError("Invalid pattern draft request")
    base = _base(model, body)
    path = _path(model.root)
    key = (model.profile, base["id"])
    row = None
    if path.exists():
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='draft'").fetchone():
                row = db.execute("SELECT revision,payload FROM draft WHERE profile=? AND pattern_id=? "
                                 "ORDER BY revision DESC LIMIT 1", key).fetchone()
    revision = row[0] if row else 0
    old = json.loads(row[1]) if row else None
    if action == "load":
        return dict(revision=revision, status="draft", currentBaseRevision=base["revision"],
                    savedBaseRevision=old["expectedRevision"] if old else None,
                    savedSnapshotId=old["snapshotId"] if old else None, stale=bool(old and
                    (old["snapshotId"] != model.snapshot_id or old["expectedRevision"] != base["revision"])),
                    **({k: old[k] for k in ("pattern", "origin", "tbd", "typedFields", "diagnostics", "issued")
                        if k in old} if old else {}))
    if type(body["storeRevision"]) is not int or body["storeRevision"] < 0:
        raise ValueError("Invalid store revision")
    if revision != body["storeRevision"]:
        raise DraftConflict("Stored draft revision changed")
    stale = bool(old and (old["snapshotId"] != model.snapshot_id or old["expectedRevision"] != base["revision"]))
    if stale and action == "save":
        raise DraftConflict("Stored draft belongs to an earlier base")
    if action == "rebase" and not stale:
        raise DraftConflict("No stale draft to rebase")
    diagnostics = _inspect(model, base, body)
    base_ids = {r["id"] for kind in ("stimulus", "expected") for r in base[kind]}
    current_ids = {r["id"] for kind in ("stimulus", "expected") for r in body["pattern"][kind]}
    previous_ids = {r["id"] for kind in ("stimulus", "expected") for r in (old or {}).get("pattern", {}).get(kind, [])}
    issued = set((old or {}).get("issued", [])) | base_ids | previous_ids
    if action != "rebase" and (current_ids & issued) - base_ids - previous_ids:
        raise ValueError("A deleted row ID cannot be reused")
    if action == "preview":
        return dict(revision=revision, status="draft", stale=stale, diagnostics=diagnostics)
    payload = {k: body[k] for k in ("snapshotId", "expectedRevision", "pattern", "origin", "tbd", "typedFields")}
    payload.update(diagnostics=diagnostics, issued=sorted(issued | current_ids),
                   rebasedFromRevision=revision if action == "rebase" else None,
                   savedAt=datetime.now(timezone.utc).isoformat())
    path.parent.mkdir(exist_ok=True)
    _path(model.root)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS draft (profile TEXT, pattern_id TEXT, revision INTEGER, "
                   "payload TEXT NOT NULL, PRIMARY KEY(profile,pattern_id,revision))")
        current = db.execute("SELECT COALESCE(MAX(revision),0) FROM draft WHERE profile=? AND pattern_id=?", key).fetchone()[0]
        if current != revision:
            raise DraftConflict("Stored draft revision changed")
        db.execute("INSERT INTO draft VALUES (?,?,?,?)",
                   (*key, revision + 1, json.dumps(payload, ensure_ascii=False, allow_nan=False)))
    return dict(revision=revision + 1, status="draft", diagnostics=diagnostics)
