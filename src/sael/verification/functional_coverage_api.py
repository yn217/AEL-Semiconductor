"""Snapshot-pinned read API for the functional coverage GUI (docs/57 9.4).

Source: a current-profile Artifact (artifactKind "coverage") whose content hash still matches and whose
file is a docs/57 9.1 candidate payload. Nothing is stored, merged or inferred; anything not backed by the
payload is reported as not_collected/unsupported/unknown, never as a confirmed value.
"""
import hashlib
import json
import re
import secrets
from collections import OrderedDict
from concurrent.futures import Future
from threading import Lock
from urllib.parse import parse_qsl

from coverage_report import check_functional_coverage, functional_coverage_digest
from functional_coverage import CoverageError, CoverageView

MAX_BYTES = 4 * 2**20
OPS = {"groups", "bins", "denominator", "matrix", "cell"}
TEXT = {"op", "artifact", "run", "group", "instance", "cross", "bin"}
NUMBERS = {"start", "size", "row_start", "row_size", "col_start", "col_size"}
ID = re.compile(r"[^\x00-\x1f]{1,200}")
_views, _builds, _lock = OrderedDict(), {}, Lock()


def _stamp(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


class ApiError(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status, self.extra = status, extra


def parse_params(query):
    pairs = parse_qsl(query, keep_blank_values=True, max_num_fields=16)
    params = dict(pairs)
    if len(params) != len(pairs) or set(params) - TEXT - NUMBERS:
        raise ApiError(400, "Invalid coverage arguments")
    for key, value in params.items():
        if key in NUMBERS and not (value.isdecimal() and len(value) <= 8):
            raise ApiError(400, "Invalid coverage arguments")
        if key in TEXT and not ID.fullmatch(value):
            raise ApiError(400, "Invalid coverage arguments")
    if params.get("op") not in OPS or not params.get("artifact"):
        raise ApiError(400, "Invalid coverage arguments")
    return params


def load_view(model, artifact_id, run_id):
    record = model.records.get(artifact_id)
    if (not record or record.get("kind") != "Artifact" or record.get("artifactKind") != "coverage"
            or model.profile not in record.get("profiles", [])):
        raise ApiError(404, "Unknown coverage artifact for this profile")
    root = model.root.resolve()
    path = (root / record["path"]).resolve()
    if root not in path.parents or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ApiError(404, "Coverage file unavailable")
    stamp = _stamp(path)
    key = (str(root), model.snapshot_id, model.profile, artifact_id, record.get("contentHash"), stamp, run_id)
    with _lock:
        if key in _views:
            _views.move_to_end(key)
            return _views[key]
        future = _builds.get(key)
        owner = future is None
        if owner:
            future = _builds[key] = Future()
    if not owner:
        return future.result()
    try:
        result = _build_view(model, record, path, stamp, run_id)
    except BaseException as error:
        with _lock:
            _builds.pop(key, None)
            future.set_exception(error)
        raise
    with _lock:
        _builds.pop(key, None)
        future.set_result(result)
        _views[key] = result
        while len(_views) > 4:
            _views.popitem(last=False)
    return result


def _build_view(model, record, path, stamp, run_id):
    content = path.read_bytes()
    if _stamp(path) != stamp or hashlib.sha256(content).hexdigest() != record.get("contentHash"):
        raise ApiError(409, "Coverage file changed after the snapshot; reload")
    try:
        data = json.loads(content)
    except ValueError:
        raise ApiError(422, "Not a functional coverage candidate payload") from None
    if not isinstance(data, dict):
        raise ApiError(422, "Not a functional coverage candidate payload")
    errors = check_functional_coverage(data)
    if errors:
        raise ApiError(422, "Invalid coverage payload", errors=errors[:20])
    digest = functional_coverage_digest(data)
    defs = [dict(d, digest=digest) for d in data.get("definitions", [])]
    bins = data.get("bins", [])
    measurements = data.get("measurements", [])
    # A registered synthetic, stale, or foreign-profile run cannot establish a hit.
    # An unregistered run remains a reported candidate with unknown provenance.
    run_records = {}
    for record_run in model.by_kind.get("EvidenceRun", ()):
        run_records.setdefault(record_run.get("runId"), []).append(record_run)
    run_states, run_artifacts = {}, {}
    for rid in {m["runId"] for m in measurements}:
        records = run_records.get(rid, [])
        active = [r for r in records if r.get("profileId") == model.profile]
        if not records:
            run_states[rid] = "unregistered"
        elif not active:
            run_states[rid] = "profile_mismatch"
        elif len(active) != 1:
            run_states[rid] = "ambiguous"
        else:
            r = active[0]
            state = model.runs.get(r["id"], "unknown")
            run_states[rid] = "synthetic" if r.get("provenance") == "synthetic" else state
            if run_states[rid] == "current":
                run_artifacts[rid] = [aid for aid in r.get("artifacts", ())
                    if model.records.get(aid, {}).get("kind") == "Artifact"
                    and model.profile in model.records[aid].get("profiles", ())]
    rejected_runs = {rid: state for rid, state in run_states.items()
                     if state not in {"current", "unregistered"}}
    accepted = [dict(m, status="unknown", hitCount=None) if m["runId"] in rejected_runs else m
                for m in measurements]
    try:
        view = CoverageView(defs, bins, accepted, snapshot_id=model.snapshot_id,
                            profile=model.profile, run_id=run_id)
    except CoverageError as error:
        raise ApiError(409 if "multiple runs" in str(error) else 400, str(error),
                       runs=sorted({m["runId"] for m in measurements})) from None
    view.rejected.extend(dict(binRef=m["binRef"], runId=m["runId"], reason=rejected_runs[m["runId"]])
                         for m in measurements if m["runId"] in rejected_runs)
    view.run_states = run_states
    view.run_artifacts = run_artifacts
    return view, record, sorted({m["runId"] for m in measurements}), digest


def _int(params, key, default):
    return int(params.get(key, default))


def respond(model, query):
    """Return (status, body) for GET .../functional-coverage/view."""
    try:
        params = parse_params(query)
        view, record, runs, digest = load_view(model, params["artifact"], params.get("run"))
        pin = dict(snapshotId=model.snapshot_id, profileId=model.profile, artifactId=record["id"],
                   contentHash=record["contentHash"], definitionDigest=digest, runId=view.run_id, runs=runs,
                   runEvidence=view.run_states.get(view.run_id, "unknown"))
        op, group, instance = params["op"], params.get("group"), params.get("instance")
        if op == "groups":
            return 200, dict(pin, covergroups=view.covergroups(), rejected=view.rejected)
        if op == "cell":
            if not params.get("bin") or not instance:
                raise ApiError(400, "bin and instance are required")
            cell = view.cell_detail(params["bin"], instance)
            locations, unresolved, seen = [], [], set()
            for scope, aid in [("bin", a) for a in cell["sourceAnchors"]] + [("definition", a) for a in cell["definitionAnchors"]]:
                if not isinstance(aid, str) or aid in seen:
                    continue
                seen.add(aid)
                anchor = model.records.get(aid, {}) if isinstance(aid, str) else {}
                artifact = model.records.get(anchor.get("artifact"), {})
                if (anchor.get("kind") == "Anchor" and aid in model.resolved and aid in model.anchor_spans
                        and artifact.get("kind") == "Artifact" and model.profile in artifact.get("profiles", ())):
                    locations.append(dict(id=aid, scope=scope, artifactId=artifact["id"], span=model.anchor_spans[aid]))
                else:
                    unresolved.append(aid)
            return 200, dict(pin, cell=dict(cell, sourceLocations=locations, unresolvedSources=unresolved,
                                           runArtifacts=view.run_artifacts.get(cell["runId"], [])))
        if op == "matrix":
            if not params.get("cross") or not instance:
                raise ApiError(400, "cross and instance are required")
            return 200, dict(pin, matrix=view.cross_matrix(
                params["cross"], instance, _int(params, "row_start", 0), _int(params, "row_size", 20),
                _int(params, "col_start", 0), _int(params, "col_size", 20)))
        if not group or not instance:
            raise ApiError(400, "group and instance are required")
        if op == "denominator":
            return 200, dict(pin, denominator=view.denominator(group, instance))
        return 200, dict(pin, table=view.bin_table(group, instance, _int(params, "start", 0), _int(params, "size", 100)))
    except ApiError as error:
        return error.status, _error(error.status, str(error), error.extra)
    except CoverageError as error:
        return 400, _error(400, str(error), {})


def _error(status, message, details):
    return dict(code=str(status), message=message, diagnosticId=secrets.token_hex(8),
                retryable=status == 409, details=details)
