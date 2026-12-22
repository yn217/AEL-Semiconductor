"""SoC evaluation fixture contract (docs/99 §8.2, §8.6 SOCFX-D01). CANDIDATE: no schema/OpenAPI type is added.

Nothing is inferred: unlisted statuses/kinds come back as `unknown`, an oracle without source anchors is never
`ready`, and nothing here reads RTL, so expectations cannot be derived from implementation values.
"""
from pathlib import Path

LAYOUT = ("specs", "rtl", "verif/sva", "verif/uvm", "verif/patterns", ".sael", "oracles", "mutations", "evidence", "diagram")
MANIFEST_FIELDS = ("fixtureId", "version", "stage", "profileRefs", "artifactDigests", "oracleRefs", "mutationRefs", "executionStatus")
ORACLE_FIELDS = ("id", "targetRefs", "initialState", "stimuli", "expectedObservations", "allowedOutcomes", "sourceAnchors", "reviewRefs")
EXECUTION_STATUS = ("not_implemented", "not_run", "DEMO")
ORACLE_KINDS = ("functional", "trace_span")


def _f(code, **extra):
    return dict(code=code, **extra)


def _nonempty_list(value):
    return isinstance(value, list) and len(value) > 0


def inventory(root):
    """SOCFX-D01: which of the proposed directories exist. Missing ones are reported, never created."""
    root = Path(root)
    missing = [d for d in LAYOUT if not (root / d).is_dir()]
    return dict(missing=missing, status="complete" if not missing else "incomplete")


def execution_status(value):
    """Only the three statuses docs/99 names are known; anything else (incl. a pass) is `unknown`."""
    return value if value in EXECUTION_STATUS else "unknown"


def check_manifest(manifest, oracles=None):
    """`oracles` = {"functional": [...], "trace_span": [...]}; oracleRefs must resolve and kinds must not overlap."""
    findings = []
    if not isinstance(manifest, dict):
        return [_f("BAD_MANIFEST")]
    for key in MANIFEST_FIELDS:
        if key not in manifest:
            findings.append(_f("MISSING_FIELD", field=key))
    for key in ("fixtureId", "version", "stage"):
        if key in manifest and not (isinstance(manifest[key], str) and manifest[key]):
            findings.append(_f("BAD_FIELD", field=key))
    for key in ("profileRefs", "oracleRefs", "mutationRefs"):
        if key in manifest and not isinstance(manifest[key], list):
            findings.append(_f("BAD_FIELD", field=key))
    if manifest.get("profileRefs") == []:
        findings.append(_f("EMPTY_PROFILE_REFS"))
    if "artifactDigests" in manifest and not isinstance(manifest["artifactDigests"], dict):
        findings.append(_f("BAD_FIELD", field="artifactDigests"))
    if "executionStatus" in manifest and execution_status(manifest["executionStatus"]) == "unknown":
        findings.append(_f("UNKNOWN_EXECUTION_STATUS", value=manifest["executionStatus"]))
    if oracles is not None:
        ids = {}
        for kind, items in oracles.items():
            if kind not in ORACLE_KINDS:
                findings.append(_f("UNKNOWN_ORACLE_KIND", kind=kind))
                continue
            for o in items:
                ids.setdefault(o.get("id"), []).append(kind)
        for oid, kinds in ids.items():
            if len(kinds) > 1:
                findings.append(_f("ORACLE_KIND_MIXED", oracleId=oid))
        refs = manifest.get("oracleRefs")
        for ref in refs if isinstance(refs, list) else []:
            if ref not in ids:
                findings.append(_f("UNRESOLVED_ORACLE_REF", ref=ref))
    return findings


def check_oracle(oracle):
    """Structural findings plus a readiness: `ready` needs anchors and a review; else `unreviewed`/`unknown`."""
    if not isinstance(oracle, dict):
        return dict(findings=[_f("BAD_ORACLE")], readiness="unknown")
    findings = [_f("MISSING_FIELD", field=k) for k in ORACLE_FIELDS if k not in oracle]
    if "id" in oracle and not (isinstance(oracle["id"], str) and oracle["id"]):
        findings.append(_f("BAD_FIELD", field="id"))
    for k in ("targetRefs", "stimuli", "expectedObservations", "allowedOutcomes", "sourceAnchors"):
        if k in oracle and not _nonempty_list(oracle[k]):
            findings.append(_f("EMPTY_FIELD", field=k))
    if "reviewRefs" in oracle and not isinstance(oracle["reviewRefs"], list):
        findings.append(_f("BAD_FIELD", field="reviewRefs"))
    if findings:
        return dict(findings=findings, readiness="unknown")
    return dict(findings=[], readiness="ready" if oracle["reviewRefs"] else "unreviewed")


def check_compatible(a, b):
    """SYS-99-02: manifests with different profileRefs are rejected, not merged."""
    pa, pb = a.get("profileRefs"), b.get("profileRefs")
    if not pa or not pb:
        return dict(status="unknown", code="NO_PROFILE")
    if set(pa) != set(pb):
        return dict(status="rejected", code="PROFILE_MISMATCH")
    return dict(status="compatible")


class AbstractQueue:
    """FIFO reference with explicit capacity; overflow/underflow are reported, never silently dropped."""

    def __init__(self, depth):
        if type(depth) is not int or depth < 1:
            raise ValueError("depth must be a positive int")
        self.depth, self.items = depth, []

    def push(self, item):
        if len(self.items) >= self.depth:
            return "overflow"
        self.items.append(item)
        return "ok"

    def pop(self):
        return ("ok", self.items.pop(0)) if self.items else ("underflow", None)


class TransactionTable:
    """Per-ID in-order tracking: a response with no outstanding request, or out of order for its ID, is flagged."""

    def __init__(self):
        self.pending = {}

    def request(self, tid, tag):
        self.pending.setdefault(tid, []).append(tag)

    def respond(self, tid, tag):
        q = self.pending.get(tid)
        if not q:
            return "unexpected_response"
        if q[0] != tag:
            return "order_violation"
        q.pop(0)
        return "ok"

    def outstanding(self):
        return sum(len(q) for q in self.pending.values())


class CreditLedger:
    def __init__(self, total):
        if type(total) is not int or total < 0:
            raise ValueError("total must be a non-negative int")
        self.total, self.used = total, 0

    def consume(self, n=1):
        if self.used + n > self.total:
            return "no_credit"
        self.used += n
        return "ok"

    def release(self, n=1):
        if n > self.used:
            return "over_release"
        self.used -= n
        return "ok"

    def leaked(self):
        return self.used


class MshrWaiterTable:
    """Miss-status table: waiters merge on a line already tracked; a full table refuses a new line."""

    def __init__(self, entries):
        if type(entries) is not int or entries < 1:
            raise ValueError("entries must be a positive int")
        self.entries, self.table = entries, {}

    def miss(self, line, waiter):
        if line in self.table:
            self.table[line].append(waiter)
            return "merged"
        if len(self.table) >= self.entries:
            return "full"
        self.table[line] = [waiter]
        return "allocated"

    def fill(self, line):
        return self.table.pop(line, None)
