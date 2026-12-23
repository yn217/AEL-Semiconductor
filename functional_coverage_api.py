"""Snapshot-pinned read API for the functional coverage GUI (docs/57 9.4).

Source: a current-profile Artifact (artifactKind "coverage") whose content hash still matches and whose
file is a docs/57 9.1 candidate payload. Nothing is stored, merged or inferred; anything not backed by the
payload is reported as not_collected/unsupported/unknown, never as a confirmed value.
"""
import hashlib
import json
import re
import secrets
from urllib.parse import parse_qsl

from coverage_report import check_functional_coverage, functional_coverage_digest
from functional_coverage import CoverageError, CoverageView

MAX_BYTES = 4 * 2**20
OPS = {"groups", "bins", "denominator", "matrix", "cell"}
TEXT = {"op", "artifact", "run", "group", "instance", "cross", "bin"}
NUMBERS = {"start", "size", "row_start", "row_size", "col_start", "col_size"}
ID = re.compile(r"[^\x00-\x1f]{1,200}")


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


def _coord(bin_def):
    coord = bin_def.pop("coord", None)
    if coord is not None and not (isinstance(coord, list) and len(coord) == 2 and
                                  all(type(v) is int and 0 <= v < 10**8 for v in coord)):
        raise ApiError(422, "Invalid cross coordinate", binId=bin_def.get("id"))
    return coord


def load_view(model, artifact_id, run_id):
    record = model.records.get(artifact_id)
    if (not record or record.get("kind") != "Artifact" or record.get("artifactKind") != "coverage"
            or model.profile not in record.get("profiles", [])):
        raise ApiError(404, "Unknown coverage artifact for this profile")
    root = model.root.resolve()
    path = (root / record["path"]).resolve()
    if root not in path.parents or not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ApiError(404, "Coverage file unavailable")
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != record.get("contentHash"):
        raise ApiError(409, "Coverage file changed after the snapshot; reload")
    try:
        data = json.loads(content)
    except ValueError:
        raise ApiError(422, "Not a functional coverage candidate payload") from None
    if not isinstance(data, dict):
        raise ApiError(422, "Not a functional coverage candidate payload")
    coords = {}
    for b in data.get("bins", []) if isinstance(data.get("bins"), list) else []:
        if isinstance(b, dict) and "id" in b:
            coord = _coord(b)
            if coord is not None:
                coords[b["id"]] = coord
    errors = check_functional_coverage(data)
    if errors:
        raise ApiError(422, "Invalid coverage payload", errors=errors[:20])
    digest = functional_coverage_digest(data)
    defs = [dict(id=d["id"], digest=digest, coverpointRefs=d["coverpointRefs"], crossRefs=d["crossRefs"],
                 sampleEvent=d["sampleEvent"], iffRef=d.get("iffRef"), sourceAnchors=d["sourceAnchors"])
            for d in data.get("definitions", [])]
    bins = [dict(b, coord=coords[b["id"]]) if b["id"] in coords else b for b in data.get("bins", [])]
    measurements = data.get("measurements", [])
    try:
        view = CoverageView(defs, bins, measurements, snapshot_id=model.snapshot_id,
                            profile=model.profile, run_id=run_id)
    except CoverageError as error:
        raise ApiError(409 if "multiple runs" in str(error) else 400, str(error),
                       runs=sorted({m["runId"] for m in measurements})) from None
    return view, record, sorted({m["runId"] for m in measurements}), digest


def _int(params, key, default):
    return int(params.get(key, default))


def respond(model, query):
    """Return (status, body) for GET .../functional-coverage/view."""
    try:
        params = parse_params(query)
        view, record, runs, digest = load_view(model, params["artifact"], params.get("run"))
        pin = dict(snapshotId=model.snapshot_id, profileId=model.profile, artifactId=record["id"],
                   contentHash=record["contentHash"], definitionDigest=digest, runId=view.run_id, runs=runs)
        op, group, instance = params["op"], params.get("group"), params.get("instance")
        if op == "groups":
            return 200, dict(pin, covergroups=view.covergroups(), rejected=view.rejected)
        if op == "cell":
            if not params.get("bin") or not instance:
                raise ApiError(400, "bin and instance are required")
            return 200, dict(pin, cell=view.cell_detail(params["bin"], instance))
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
