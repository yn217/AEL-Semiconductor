"""GUI-030 migration ledger: MigrationRecord validation and L/M/V/X set arithmetic."""

import re
from release_gate import identified_human_approval

STATUSES = ("INVENTORIED", "MAPPED", "UNRESOLVED", "PLANNED", "IMPLEMENTING", "COMPATIBLE",
            "VERIFIED", "DEPRECATED", "REMOVED", "BLOCKED", "ROLLED_BACK")
MAPPING_KINDS = ("1:1", "1:N", "N:1", "N:M", "NEW", "LEGACY_ONLY", "CONFLICT", "UNKNOWN")
STAGES = tuple("M%d" % i for i in range(11))
REQUIRED = ("legacyId", "sourcePath", "legacyBehavior", "mappingKind", "migrationStrategy",
            "risk", "owner", "status", "evidenceDigest")
TARGET_FIELDS = ("targetSpecId", "targetComponentId")
MAPPED_STATUSES = ("MAPPED", "PLANNED", "IMPLEMENTING", "COMPATIBLE", "VERIFIED",
                   "DEPRECATED", "REMOVED")
DEPRECATION_FIELDS = ("alternativePath", "usageImpact", "dataCompatibility", "approval",
                      "notification", "rollback")
STRATEGIES = ("reuse", "adapter", "local-refactor", "staged-replace", "new", "deprecation-candidate")


def validate_record(rec):
    if not isinstance(rec, dict):
        raise ValueError("record must be an object")
    for k in REQUIRED:
        if not rec.get(k):
            raise ValueError("missing field: " + k)
    if not isinstance(rec["evidenceDigest"], str) or not re.fullmatch(r"[a-f0-9]{64}", rec["evidenceDigest"]):
        raise ValueError("evidenceDigest must be sha256 hex")
    if rec["status"] not in STATUSES:
        raise ValueError("unknown status: %s" % rec["status"])
    if rec["mappingKind"] not in MAPPING_KINDS:
        raise ValueError("unknown mappingKind: %s" % rec["mappingKind"])
    if rec["migrationStrategy"] not in STRATEGIES:
        raise ValueError("unknown migrationStrategy: %s" % rec["migrationStrategy"])
    kind, status = rec["mappingKind"], rec["status"]
    if kind in ("UNKNOWN", "CONFLICT") and status not in ("INVENTORIED", "UNRESOLVED", "BLOCKED"):
        raise ValueError("%s mapping cannot reach status %s" % (kind, status))
    if status in MAPPED_STATUSES and kind in ("1:1", "1:N", "N:1", "N:M", "NEW"):
        if not all(rec.get(f) for f in TARGET_FIELDS):
            raise ValueError("mapped record needs targetSpecId and targetComponentId")
    if status in ("COMPATIBLE", "VERIFIED") and not rec.get("testIds"):
        raise ValueError("%s requires testIds" % status)
    if status in ("DEPRECATED", "REMOVED"):
        dep = rec.get("deprecation")
        if not isinstance(dep, dict) or not all(dep.get(f) for f in DEPRECATION_FIELDS):
            raise ValueError("deprecation needs " + ", ".join(DEPRECATION_FIELDS))
        approval = dep["approval"]
        if (not identified_human_approval(approval) or approval["reviewerId"] == rec["owner"]
                or approval.get("legacyId") != rec["legacyId"]
                or approval.get("evidenceDigest") != rec["evidenceDigest"]):
            raise ValueError("deprecation approval must be by a party other than the owner")
    return rec


def validate_ledger(records):
    seen = set()
    for r in records:
        validate_record(r)
        if r["legacyId"] in seen:
            raise ValueError("duplicate legacyId: " + r["legacyId"])
        seen.add(r["legacyId"])
    return records


def summarize(records, legacy_universe=None):
    """L = legacy functions, M = mapped, V = compatibility verified, X = approved removals.

    A legacy function absent from the ledger is reported as unknown, never as unneeded.
    """
    validate_ledger(records)
    by_id = {r["legacyId"]: r for r in records}
    L = set(by_id) | set(legacy_universe or ())
    M = {i for i, r in by_id.items() if r["status"] in MAPPED_STATUSES
         and r["mappingKind"] not in ("UNKNOWN", "CONFLICT")}
    V = {i for i, r in by_id.items() if r["status"] in ("COMPATIBLE", "VERIFIED")}
    X = {i for i, r in by_id.items() if r["status"] in ("DEPRECATED", "REMOVED")}
    unlisted = L - set(by_id)
    return {
        "L": sorted(L), "unmapped": sorted(L - M - X), "unverified": sorted(L - V - X),
        "unlisted": sorted(unlisted),
        "unknown": sorted(i for i, r in by_id.items() if r["mappingKind"] == "UNKNOWN"),
        "complete": legacy_universe is not None and bool(L) and not (L - M - X) and not (L - V - X) and not unlisted
        and all(r["mappingKind"] not in ("UNKNOWN", "CONFLICT") for r in records),
    }


def compare_inventories(before, after, records):
    """Compare static control inventories against the migration ledger.

    Missing controls remain blockers unless the ledger records an approved removal.
    This does not certify handlers, shortcuts or dynamic controls.
    """
    validate_ledger(records)
    def index(inventory):
        controls = inventory.get("controls")
        if not isinstance(controls, list):
            raise ValueError("control inventory required")
        out = {}
        for control in controls:
            key = control.get("legacyId")
            if not isinstance(key, str) or not key or key in out:
                raise ValueError("invalid or duplicate control ID")
            out[key] = control
        return out
    old, new = index(before), index(after)
    ledger = {r["legacyId"]: r for r in records}
    removed = set(old) - set(new)
    approved = {i for i in removed if ledger.get(i, {}).get("status") == "REMOVED"}
    changed = [i for i in sorted(set(old) & set(new))
               if any(old[i].get(k) != new[i].get(k) for k in ("tag", "label"))]
    return dict(added=sorted(set(new)-set(old)), removed=sorted(removed),
                approvedRemovals=sorted(approved), removalBlockers=sorted(removed-approved),
                changed=changed, unmapped=sorted(set(old)-set(ledger)),
                scope="static control inventory only", dynamicBehavior="UNKNOWN")
