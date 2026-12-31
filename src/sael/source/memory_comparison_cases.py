"""Read explicitly reviewed local memory comparison cases for the Viewer API.

The caller supplies the current review decisions and resolved anchor IDs from
its trusted review store. A file alone never authorizes a case.
"""
import hashlib
import json

from sael.core.memory_contract import comparison_payload
from sael.source.model_loader import read_object, safe_path


def case_digest(case):
    data = json.dumps(case, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _addresses(values):
    if not isinstance(values, dict):
        raise ValueError("Memory addresses must be an object")
    out = {}
    for key, value in values.items():
        if not isinstance(key, str) or not key.isascii() or not key.isdecimal() or str(int(key)) != key:
            raise ValueError("Address keys must be canonical nonnegative decimal strings")
        out[int(key)] = value
    return out


def load_reviewed_memory_cases(root, relative_path, *, snapshot, profile, reviews, anchor_ids):
    """Return API-compatible cases only after scope, review and source checks.

    Reviews are keyed by case ID and contain decision, snapshot, profile and
    digest. Missing or stale reviews reject the bundle. The path must be an
    explicitly selected project-local file.
    """
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile)):
        raise ValueError("Snapshot and profile are required")
    if not isinstance(reviews, dict) or anchor_ids is None:
        raise ValueError("Current reviews and resolved anchors are required")
    bundle = read_object(safe_path(root, relative_path), root=root)
    return _validate_cases(bundle, snapshot=snapshot, profile=profile, reviews=reviews, anchor_ids=anchor_ids)


def _validate_cases(bundle, *, snapshot, profile, reviews, anchor_ids):
    if (not isinstance(bundle, dict) or set(bundle) != {"snapshot", "profile", "cases"}
            or (bundle["snapshot"], bundle["profile"]) != (snapshot, profile)
            or not isinstance(bundle["cases"], list)):
        raise ValueError("Invalid or stale memory case bundle")
    catalog, seen, cases = set(anchor_ids), set(), []
    for case in bundle["cases"]:
        if not isinstance(case, dict) or set(case) - {"id", "memory", "pre", "accesses", "observations", "previousOutput", "bankPolicy", "lifecycle"}:
            raise ValueError("Invalid memory case")
        cid = case.get("id")
        if not isinstance(cid, str) or not cid.strip() or cid in seen:
            raise ValueError("Missing or duplicate memory case ID")
        seen.add(cid)
        review = reviews.get(cid)
        if (not isinstance(review, dict) or review.get("decision") != "approved"
                or (review.get("snapshot"), review.get("profile"), review.get("digest"))
                != (snapshot, profile, case_digest(case))):
            raise ValueError("Missing or stale memory case review: " + cid)
        memory = case.get("memory")
        if not isinstance(memory, dict):
            raise ValueError("Memory must be an object")
        for source in [memory, *memory.get("collisionRules", [])]:
            refs = source.get("sourceAnchors") if isinstance(source, dict) else None
            if (not isinstance(refs, list) or not refs or any(not isinstance(r, str) or r not in catalog for r in refs)):
                raise ValueError("Unresolved memory source anchor: " + cid)
        bank_policy = case.get("bankPolicy")
        if bank_policy is not None:
            refs = bank_policy.get("sourceAnchors") if isinstance(bank_policy, dict) else None
            if (not isinstance(refs, list) or not refs
                    or any(not isinstance(r, str) or r not in catalog for r in refs)):
                raise ValueError("Unresolved bank policy anchor: " + cid)
        lifecycle = case.get('lifecycle')
        if lifecycle is not None:
            refs = lifecycle.get('sourceAnchors') if isinstance(lifecycle, dict) else None
            if (not isinstance(refs, list) or not refs
                    or any(not isinstance(r, str) or r not in catalog for r in refs)):
                raise ValueError('Unresolved lifecycle anchor: ' + cid)
        pre = _addresses(case.get("pre", {}))
        observations = case.get("observations", {})
        if not isinstance(observations, dict):
            raise ValueError("Observations must be an object")
        # The Core checks observation scope and reports stale evidence.
        accesses = case.get("accesses", [])
        comparison_payload(memory, pre, accesses, observations, snapshot, profile, case.get("previousOutput"),
                           bank_policy=bank_policy, lifecycle=lifecycle)
        cases.append(dict(case, pre=pre, accesses=accesses, observations=observations, profile=profile))
    return cases


def project_memory_cases(model):
    """Read candidate cases from reviewed project records in the active model.

    The extension is provisional. The normal project review binds the entire
    target record, including the case, to its current source/profile digest.
    """
    from sael.source.contract_scope import project_anchor_catalog
    snapshot, profile = model.snapshot_id, model.profile
    catalog = project_anchor_catalog(model, snapshot, profile)
    if catalog is None:
        return []
    cases, reviews = [], {}
    for target, review in model.reviews.items():
        record = model.records.get(target, {})
        case = record.get('extensions', {}).get('memoryComparisonCase')
        if case is None:
            continue
        if (not isinstance(review, dict) or review.get('decision') != 'approved'
                or review.get('targetDigest') != model.target_digest(target)
                or not isinstance(case, dict) or case.get('id') != target):
            raise ValueError('Invalid or stale memory case review: ' + target)
        cases.append(case)
        reviews[target] = dict(decision='approved', snapshot=snapshot, profile=profile, digest=case_digest(case))
    return _validate_cases(dict(snapshot=snapshot, profile=profile, cases=cases), snapshot=snapshot,
                           profile=profile, reviews=reviews, anchor_ids=catalog)
