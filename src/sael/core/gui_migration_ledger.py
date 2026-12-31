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


def validate_mapping_groups(records, groups):
    """Check explicit many-to-many mappings without collapsing legacy identities.

    Groups contain legacyIds and targetIds. Unmapped/new/conflicting records
    remain outside these groups and are reported by the ledger summary.
    """
    validate_ledger(records)
    ledger = {r['legacyId']: r for r in records}
    seen = set()
    for group in groups:
        legacy, targets = group.get('legacyIds'), group.get('targetIds')
        if any(not isinstance(ids, list) or not ids or
               any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids))
               for ids in (legacy, targets)):
            raise ValueError('mapping group needs unique legacyIds and targetIds')
        kind = ('1' if len(legacy) == 1 else 'N') + ':' + ('1' if len(targets) == 1 else 'N' if len(legacy) == 1 else 'M')
        linked = set()
        for key in legacy:
            if key in seen or key not in ledger or ledger[key]['mappingKind'] != kind:
                raise ValueError('inconsistent mapping group: ' + key)
            record = ledger[key]
            components = record.get('targetComponentIds', [record.get('targetComponentId')])
            if (not isinstance(components, list) or not components or
                    any(not isinstance(c, str) or not c for c in components) or
                    len(components) != len(set(components)) or not set(components) <= set(targets)):
                raise ValueError('inconsistent target components: ' + key)
            linked.update(components)
            seen.add(key)
        if linked != set(targets):
            raise ValueError('inconsistent target components in mapping group')
    required = {key for key, r in ledger.items() if r['status'] in MAPPED_STATUSES
                and r['mappingKind'] in ('1:1', '1:N', 'N:1', 'N:M')}
    if required - seen:
        raise ValueError('missing mapping group: ' + ', '.join(sorted(required - seen)))
    return True


def summarize(records, legacy_universe=None):
    """L = legacy functions, M = mapped, V = compatibility verified, X = approved removals.

    A legacy function absent from the ledger is reported as unknown, never as unneeded.
    """
    validate_ledger(records)
    by_id = {r["legacyId"]: r for r in records}
    legacy = {i for i, r in by_id.items() if r["mappingKind"] != "NEW"}
    L = legacy | set(legacy_universe or ())
    mapped_kinds = {"1:1", "1:N", "N:1", "N:M"}
    M = {i for i, r in by_id.items() if r["status"] in MAPPED_STATUSES
         and r["mappingKind"] in mapped_kinds}
    V = {i for i in M if by_id[i]["status"] in ("COMPATIBLE", "VERIFIED")}
    # Deprecation is a transition period. Only an approved removal closes X.
    X = {i for i, r in by_id.items() if r["status"] == "REMOVED" and i in legacy}
    unlisted = L - legacy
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


def compare_behavior_contracts(before, after, records, legacy_universe=None):
    """Compare explicit behavior inventories. Missing behavior evidence stays unknown.

    Inventories identify routes, handlers, shortcuts, deep links and storage
    formats independently of DOM IDs. A changed contract needs verification or
    an approved removal in the migration ledger.
    """
    validate_ledger(records)
    fields = ("route", "handler", "shortcut", "deepLink", "storageFormat", "behaviorDigest")
    def index(items):
        if not isinstance(items, list):
            raise ValueError("behavior inventory required")
        out = {}
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("legacyId"), str) or not item["legacyId"]:
                raise ValueError("invalid behavior ID")
            key = item["legacyId"]
            if key in out:
                raise ValueError("duplicate behavior ID: " + key)
            out[key] = item
        return out
    old, new = index(before), index(after)
    ledger = {r["legacyId"]: r for r in records}
    removed, changed, unknown, unverified = [], [], [], []
    for key, source in old.items():
        target = new.get(key)
        record = ledger.get(key, {})
        if not isinstance(source.get("behaviorDigest"), str) or not re.fullmatch(r"[a-f0-9]{64}", source["behaviorDigest"]):
            unknown.append(key)
        if target is None:
            removed.append(key)
            if record.get("status") != "REMOVED":
                unverified.append(key)
            continue
        if not isinstance(target.get("behaviorDigest"), str) or not re.fullmatch(r"[a-f0-9]{64}", target["behaviorDigest"]):
            if key not in unknown:
                unknown.append(key)
        if any(source.get(field) != target.get(field) for field in fields):
            changed.append(key)
            if record.get("status") != "VERIFIED" or record.get("evidenceDigest") != target.get("behaviorDigest"):
                unverified.append(key)
    unmapped = sorted(set(old) - set(ledger))
    if legacy_universe is not None and (not isinstance(legacy_universe, list) or
            any(not isinstance(i, str) or not i for i in legacy_universe) or
            len(legacy_universe) != len(set(legacy_universe))):
        raise ValueError('legacy universe must contain unique IDs')
    expected = set(legacy_universe) if legacy_universe is not None else set(old)
    missing_baseline = sorted(expected - set(old))
    unexpected_baseline = sorted(set(old) - expected)
    return dict(added=sorted(set(new)-set(old)), removed=sorted(removed), changed=sorted(changed),
                unknown=sorted(unknown), unverified=sorted(unverified), unmapped=unmapped,
                missingBaseline=missing_baseline, unexpectedBaseline=unexpected_baseline,
                complete=bool(old) and not (unknown or unverified or unmapped or missing_baseline or unexpected_baseline))


def evaluate_rollback(plan):
    """Evaluate supplied rollback evidence without executing a rollback."""
    layers = plan.get("layers")
    if not isinstance(layers, list) or not layers or not all(isinstance(v, str) for v in layers) or len(layers) != len(set(layers)):
        return dict(status="BLOCKED", reasons=["rollback layers required"])
    reasons = []
    for layer in layers:
        if layer not in ("ui-flag", "frontend", "api", "schema-data"):
            reasons.append("unknown layer: " + str(layer))
    if plan.get("targetCanReadCurrentSchema") is not True:
        reasons.append("target schema compatibility unverified")
    evidence = ["preservationTestDigest"]
    if "schema-data" in layers:
        evidence.extend(("backupDigest", "restoreTestDigest"))
    for field in evidence:
        value = plan.get(field)
        if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
            reasons.append(field + " required")
    stops = plan.get("stopConditions")
    procedure = plan.get("recoveryProcedure")
    if (not isinstance(stops, list) or not stops or any(not isinstance(v, str) or not v.strip() for v in stops)
            or not isinstance(procedure, str) or not procedure.strip()):
        reasons.append("stop conditions and recovery procedure required")
    return dict(status="BLOCKED" if reasons else "REQUIRES_EVIDENCE_REVIEW", reasons=reasons)


def evaluate_flag_contract(flag, now, *, retiring=False):
    """Check a proposed staged UI switch without changing persisted state.

    now is an aware datetime supplied by the caller. Evidence remains subject
    to review; a well-formed contract alone never authorizes rollout.
    """
    from datetime import datetime
    reasons = []
    for field in ('workId', 'audience', 'schemaCompatibility', 'expiresAt'):
        if not flag.get(field):
            reasons.append(field + ' required')
    if not isinstance(flag.get('dependencyIds'), list):
        reasons.append('dependencyIds required')
    try:
        expiry = datetime.fromisoformat(flag.get('expiresAt', '').replace('Z', '+00:00'))
        if expiry.tzinfo is None or now.tzinfo is None or (expiry <= now and not retiring):
            reasons.append('flag expired or timezone missing')
    except (ValueError, TypeError, AttributeError):
        reasons.append('invalid expiry')
    for field in ('sharedCanonicalStore', 'sharedCAS', 'sharedIdempotency',
                  'draftPreserved', 'selectionPreserved', 'permissionsRechecked', 'snapshotBound'):
        if flag.get(field) is not True:
            reasons.append(field + ' unverified')
    digest = flag.get('evidenceDigest')
    if not isinstance(digest, str) or not re.fullmatch(r'[a-f0-9]{64}', digest):
        reasons.append('evidenceDigest required')
    return dict(status='BLOCKED' if reasons else 'REQUIRES_EVIDENCE_REVIEW', reasons=reasons)


def evaluate_flag_rollout(flags, now, no_flags_reason=None, *, retiring=()):
    """Validate staged switches and their dependency order without enabling them."""
    if not isinstance(flags, list) or len(flags) > 256:
        return dict(status='BLOCKED', reasons=['feature flag inventory required'], order=[])
    if not flags:
        return dict(status='REQUIRES_EVIDENCE_REVIEW' if isinstance(no_flags_reason, str) and no_flags_reason.strip()
                    else 'BLOCKED', reasons=[] if isinstance(no_flags_reason, str) and no_flags_reason.strip()
                    else ['no-flags justification required'], order=[])
    indexed, reasons = {}, []
    for flag in flags:
        work = flag.get('workId') if isinstance(flag, dict) else None
        if not isinstance(work, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', work) or work in indexed:
            reasons.append('invalid or duplicate workId')
            continue
        indexed[work] = flag
        reasons.extend(work + ': ' + reason for reason in evaluate_flag_contract(
            flag, now, retiring=work in retiring)['reasons'])
    deps = {}
    for work, flag in indexed.items():
        values = flag.get('dependencyIds')
        if (not isinstance(values, list) or any(not isinstance(v, str) or v not in indexed for v in values)
                or len(values) != len(set(values))):
            reasons.append(work + ': unknown or duplicate dependency')
            deps[work] = set()
            continue
        deps[work] = set(values)
        for dependency in values:
            if indexed[dependency].get('schemaCompatibility') != flag.get('schemaCompatibility'):
                reasons.append(work + ': incompatible dependency schema ' + dependency)
            if indexed[dependency].get('audience') != flag.get('audience'):
                reasons.append(work + ': dependency audience mismatch ' + dependency)
    order = []
    while deps:
        ready = sorted(work for work, values in deps.items() if not values)
        if not ready:
            reasons.append('dependency cycle: ' + ', '.join(sorted(deps)))
            break
        order.extend(ready)
        for work in ready:
            del deps[work]
        for values in deps.values():
            values.difference_update(ready)
    return dict(status='BLOCKED' if reasons else 'REQUIRES_EVIDENCE_REVIEW', reasons=reasons, order=order)


def preview_flag_transition(flags, enabled, desired, audience, workspace, now):
    """Plan a scoped switch without enabling flags or modifying workspace data."""
    # Expiry must prevent activation, while still allowing an enabled flag to
    # be switched off during recovery. Keep all other contract checks active.
    retiring = (set(enabled) - set(desired) if isinstance(enabled, list) and isinstance(desired, list)
                and all(isinstance(v, str) for v in enabled + desired) else set())
    rollout = evaluate_flag_rollout(flags, now, retiring=retiring)
    reasons = list(rollout['reasons'])
    if not flags:
        reasons.append('flag inventory required')
    if not isinstance(audience, str) or not audience.strip():
        reasons.append('audience required')
    indexed = {f['workId']: f for f in flags if isinstance(f, dict) and isinstance(f.get('workId'), str)} if isinstance(flags, list) else {}
    for name, values in (('enabled', enabled), ('desired', desired)):
        if (not isinstance(values, list) or any(not isinstance(v, str) or v not in indexed for v in values)
                or len(values) != len(set(values))):
            reasons.append(name + ' must contain unique known work IDs')
    if reasons:
        return dict(status='BLOCKED', reasons=reasons, enable=[], disable=[], canonicalChanged=False)
    before, after = set(enabled), set(desired)
    for work in sorted(before | after):
        if indexed[work].get('audience') != audience:
            reasons.append(work + ': audience mismatch')
    for label, state in (('enabled', before), ('desired', after)):
        for work in sorted(state):
            if not set(indexed[work]['dependencyIds']) <= state:
                reasons.append(label + ': missing dependency for ' + work)
    if not isinstance(workspace, dict) or not all(workspace.get(k) for k in ('projectId', 'snapshotId', 'profileId')):
        reasons.append('workspace context required')
    elif (type(workspace.get('dirty')) is not bool or
          (workspace['dirty'] and not re.fullmatch(r'[a-f0-9]{64}', str(workspace.get('draftDigest', ''))))):
        reasons.append('dirty draft checkpoint required')
    if reasons:
        # A blocked preview must not expose executable switch operations.
        return dict(status='BLOCKED', reasons=reasons, enable=[], disable=[], canonicalChanged=False)
    order = rollout['order']
    enable = [w for w in order if w in after - before]
    disable = [w for w in reversed(order) if w in before - after]
    import hashlib
    import json
    try:
        payload = json.dumps([sorted(flags, key=lambda flag: flag['workId']), sorted(before), sorted(after),
                              audience, workspace, enable, disable],
                             sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (TypeError, ValueError):
        return dict(status='BLOCKED', reasons=['invalid transition data'], enable=[], disable=[], canonicalChanged=False)
    return dict(status='REQUIRES_EVIDENCE_REVIEW', reasons=[], enable=enable, disable=disable,
                previewDigest=hashlib.sha256(payload).hexdigest(), canonicalChanged=False)


def evaluate_data_preview(before, after):
    """Validate a migration preview's preserved records before any commit.

    Unknown fields are retained. Unconvertible or missing records are
    quarantined for review and never synthesized from defaults.
    """
    import json
    fields = ('sourceDigest', 'references', 'approvalHistory', 'evidence', 'expectedSet')

    def same_json(left, right):
        # Python considers True == 1. Migration must retain JSON types too.
        try:
            return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError):
            return False
    def index(rows):
        if not isinstance(rows, list):
            raise ValueError('record inventory required')
        result = {}
        for row in rows:
            key = row.get('id') if isinstance(row, dict) else None
            if not isinstance(key, str) or not key or key in result:
                raise ValueError('invalid or duplicate record ID')
            result[key] = row
        return result
    old, new = index(before), index(after)
    quarantine = {}
    for key, source in old.items():
        target = new.get(key)
        if target is None:
            quarantine[key] = ['missing converted record']
            continue
        reasons = []
        for field in fields:
            if field not in source or field not in target or not same_json(source[field], target[field]):
                reasons.append(field + ' not preserved')
        digest = source.get('sourceDigest')
        if not isinstance(digest, str) or not re.fullmatch(r'[a-f0-9]{64}', digest):
            reasons.append('invalid sourceDigest')
        for field in sorted(source.keys() - target.keys() - set(fields)):
            reasons.append(field + ' unknown field lost')
        for field in sorted((source.keys() & target.keys()) - set(fields)):
            if not same_json(source[field], target[field]):
                reasons.append(field + ' unknown field changed')
        if reasons:
            quarantine[key] = reasons
    unexpected = sorted(set(new) - set(old))
    return dict(status='BLOCKED' if quarantine or unexpected or not old else 'REQUIRES_EVIDENCE_REVIEW',
                quarantine=quarantine, unexpected=unexpected)


def evaluate_migration_evidence(preview, rollback_plans):
    """Check migration evidence structure; independent evidence review remains required."""
    if not isinstance(preview, dict) or not isinstance(rollback_plans, list) or not 1 <= len(rollback_plans) <= 64:
        return dict(status='BLOCKED', reasons=['data preview and rollback plans required'])
    if not isinstance(preview.get('before'), list) or not isinstance(preview.get('after'), list):
        return dict(status='BLOCKED', reasons=['before and after inventories required'])
    data = evaluate_data_preview(preview.get('before'), preview.get('after'))
    if any(not isinstance(plan, dict) for plan in rollback_plans):
        return dict(status='BLOCKED', reasons=['invalid rollback plan'], data=data)
    plans = [evaluate_rollback(plan) for plan in rollback_plans]
    layers = {layer for plan in rollback_plans if isinstance(plan.get('layers'), list)
              for layer in plan['layers'] if isinstance(layer, str)}
    missing = sorted({'ui-flag', 'frontend', 'api', 'schema-data'} - layers)
    blocked = missing or data['status'] == 'BLOCKED' or any(p['status'] == 'BLOCKED' for p in plans)
    return dict(status='BLOCKED' if blocked else 'REQUIRES_EVIDENCE_REVIEW',
                data=data, rollback=plans, missingLayers=missing)
