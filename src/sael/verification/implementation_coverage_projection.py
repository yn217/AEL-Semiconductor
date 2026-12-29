"""Project current registered verification evidence into a scoped coverage view."""
from contextlib import closing, nullcontext
import json
import sqlite3

from security_confidentiality import check_relative_path
from sael.verification.verification_impl_review import ROLE_APPLICABILITY
from sael.verification.verification_semantic_store import ASPECTS, context


def project(model, index, pattern_id, kind, offset=0):
    if kind not in ROLE_APPLICABILITY or type(offset) is not int or not 0 <= offset <= 10**9:
        raise ValueError("Invalid coverage scope")
    pattern = model.records.get(pattern_id, {})
    if pattern.get("kind") != "VerificationPattern" or model.profile not in pattern.get("profiles", ()):
        raise ValueError("Active verification pattern required")
    checkpoints = pattern.get("expected", ())
    by_checkpoint = {c["id"]: set(c.get("obligationRefs", ())) for c in checkpoints}
    expected = set().union(*by_checkpoint.values()) if by_checkpoint else set()
    roles = {oid: set() for oid in expected}
    path = check_relative_path(model.root, ".sael-workbench/verification-semantic.sqlite3")
    for suffix in ("-journal", "-wal", "-shm"):
        check_relative_path(model.root, ".sael-workbench/verification-semantic.sqlite3" + suffix)
    connection = closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) if path.exists() else nullcontext(None)
    required = set(ROLE_APPLICABILITY[kind])
    with connection as db:
        if db is not None:
            for tid in index.get(pattern_id, ()):
                trace = model.records[tid]
                role = trace.get("role", "").upper()
                cp = trace["from"].get("fieldId")
                if role not in required or not by_checkpoint.get(cp):
                    continue
                ctx = context(model, tid)
                if not ctx["eligible"] or ctx["reviewState"] != "approved":
                    continue
                rows = db.execute("SELECT aspect,body FROM judgment WHERE trace=? ORDER BY aspect,version DESC", (tid,))
                latest = {}
                for aspect, body in rows:
                    if aspect not in latest:
                        latest[aspect] = json.loads(body)
                # No aspect applicability contract exists yet. Count only full
                # current confirmation; expose this conservative rule to users.
                if not all(a in latest and latest[a].get("state") == "MATCH"
                           and all(latest[a].get(k) == ctx[k] for k in ("snapshotId", "profileId", "traceDigest"))
                           for a in ASPECTS):
                    continue
                for oid in by_checkpoint[cp]:
                    roles[oid].add(role)
    rows = [dict(obligationId=oid, missingRoles=sorted(required - roles[oid])) for oid in sorted(expected)]
    implemented = sum(not row["missingRoles"] for row in rows)
    return dict(patternId=pattern_id, kind=kind, denominator=len(rows), implemented=implemented,
                approved=None, excluded=None, rule="all-current-aspects-match",
                start=offset, next=offset+50 if offset+50 < len(rows) else None,
                items=rows[offset:offset+50])
