"""Deterministic, version-pinned context collection and pre-dispatch inspection.

Units are supplied by the caller's authorized source index. Document text is
always data. Collection does not approve candidates or invoke a provider.
"""
from collections import deque
from hashlib import sha256
import json

from ai_policy_gate import evaluate_policy, READY

ORDER = ("target", "acceptance", "common", "reference", "exception", "term",
         "hierarchy", "pattern", "rtl")
REASONS = {"missing", "denied", "budget", "unsupported", "not_relevant"}
REPRESENTATIONS = {"raw", "summary", "structured"}
BLIND_FIELDS = {"conclusion", "confidence", "candidateBody", "generatorConclusion",
                "candidate", "candidate_body", "generator_conclusion", "generator_confidence"}


def digest(value):
    raw = value if isinstance(value, bytes) else json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()
    return sha256(raw).hexdigest()


def unit_key(unit):
    return (unit["unitId"], unit["scopeKey"])


def _key(ref):
    if not isinstance(ref, (list, tuple)) or len(ref) != 2 or not all(isinstance(x, str) and x for x in ref):
        raise ValueError("reference must contain unitId and scopeKey")
    return tuple(ref)


def manifest_digest(manifest):
    return digest({k: v for k, v in manifest.items() if k != "digest"})


def collect_context(*, task_id, snapshot_id, profile_id, targets, units, dependencies,
                    allowlist, token_budget, template_version, role="generation", searches=()):
    """Collect registered dependencies. A dependency has from/to keys and required.

    Units carry content bytes or text, a declared rawDigest, estimatedTokens,
    category and representation. References are (unitId, scopeKey) pairs.
    """
    if type(token_budget) is not int or token_budget < 1:
        raise ValueError("tokenBudget must be positive")
    if not all(isinstance(x, str) and x for x in (task_id, snapshot_id, profile_id, template_version, role)):
        raise ValueError("task, snapshot, profile, template and role are required")
    catalog = {}
    for unit in units:
        key = unit_key(unit)
        if key in catalog:
            raise ValueError("duplicate scoped unit")
        catalog[key] = unit
    outgoing = {}
    for dep in dependencies:
        outgoing.setdefault(_key(dep["from"]), []).append((_key(dep["to"]), dep.get("required") is True))
    allowed = set(allowlist)
    roots = sorted({_key(t) for t in targets})
    if not roots:
        raise ValueError("at least one target is required")

    def make(group):
        pending = deque((key, True) for key in group)
        visited, required, omitted = set(), {}, []
        while pending:
            key, mandatory = pending.popleft()
            if key in visited and (not mandatory or required.get(key)):
                continue
            visited.add(key)
            required[key] = required.get(key, False) or mandatory
            for dest, needed in sorted(outgoing.get(key, ())):
                pending.append((dest, mandatory and needed))
        def rank(k):
            return (ORDER.index(catalog[k]["category"]) if k in catalog and
                    catalog[k].get("category") in ORDER else len(ORDER), k)
        # Reserve capacity for every required unit before considering optional material.
        ordered = sorted(visited, key=lambda k: (not required[k], rank(k)))
        provided, used, blocked = [], 0, False
        for key in ordered:
            u = catalog.get(key)
            mandatory = required[key]
            reason = None
            if u is None:
                reason = "missing"
            elif u.get("artifactId") not in allowed or u.get("denied") is True:
                reason = "denied"
            elif role == "independent_review" and (u.get("sourceLayer") in BLIND_FIELDS or
                    u.get("generatorOnly") is True or u.get("category") in BLIND_FIELDS):
                reason = "denied"
            elif (u.get("snapshotId"), u.get("profileId")) != (snapshot_id, profile_id):
                reason = "unsupported"
            elif u.get("representation") not in REPRESENTATIONS or u.get("category") not in ORDER:
                reason = "unsupported"
            elif mandatory and u["representation"] != "raw":
                reason = "unsupported"
            elif type(u.get("estimatedTokens")) is not int or u["estimatedTokens"] < 0:
                reason = "unsupported"
            if reason is None and used + u["estimatedTokens"] > token_budget:
                reason = "budget"
            if reason:
                omitted.append({"key": list(key), "reason": reason, "required": mandatory})
                blocked |= mandatory
                continue
            used += u["estimatedTokens"]
            provided.append({k: u.get(k) for k in ("unitId", "scopeKey", "artifactId", "span",
                             "rawDigest", "representation", "sourceLayer", "representationDigest", "sourceRef")} |
                            {"required": mandatory, "estimatedTokens": u["estimatedTokens"]})
        provided.sort(key=lambda u: rank(unit_key(u)))
        m = {"taskId": task_id, "snapshotId": snapshot_id, "profileId": profile_id,
             "targetKeys": [list(k) for k in group], "role": role, "artifactAllowlist": sorted(allowed),
             "requiredRefs": [list(k) for k in sorted(required) if required[k]],
             "providedUnits": provided, "omittedUnits": omitted, "searchQueries": list(searches),
             "tokenBudget": token_budget, "estimatedTokens": used, "templateVersion": template_version,
             "status": "blocked" if blocked else "partial" if omitted else "ready"}
        m["id"] = "CTX-" + digest(m)[:24]
        return dict(m, digest=manifest_digest(m))

    whole = make(roots)
    if whole["status"] == "blocked" and len(roots) > 1 and any(
            x["reason"] == "budget" and x["required"] for x in whole["omittedUnits"]):
        children = [make([root]) for root in roots]
        return {"status": "split" if all(c["status"] != "blocked" for c in children) else "blocked",
                "parent": whole, "children": children}
    return {"status": whole["status"], "parent": whole, "children": []}


def inspect_manifest(manifest, units, *, snapshot_id, profile_id, allowlist, role,
                     provider_id=None, is_local=True, policy=None, external_send_enabled=False):
    """Validate current source bytes and authorization immediately before delivery."""
    errors, quoted = [], []
    if manifest.get("digest") != manifest_digest(manifest):
        errors.append("manifest_digest")
    if (manifest.get("snapshotId"), manifest.get("profileId")) != (snapshot_id, profile_id):
        errors.append("stale")
    if manifest.get("role") != role:
        errors.append("role_mismatch")
    if manifest.get("status") == "blocked":
        errors.append("blocked_manifest")
    catalog = {unit_key(u): u for u in units}
    allowed = set(allowlist) & set(manifest.get("artifactAllowlist", ()))
    supplied, provenance_keys, checked = set(), set(), set()
    def provenance(key, trail):
        # Iterative traversal avoids recursion limits and rechecking shared sources.
        active, stack = set(trail), [(key, False)]
        while stack:
            current, leaving = stack.pop()
            if leaving:
                active.remove(current)
                checked.add(current)
                continue
            if current in active:
                errors.append("provenance_cycle:" + repr(current))
                continue
            if current in checked:
                continue
            u = catalog.get(current)
            if not u:
                errors.append("provenance_missing:" + repr(current))
                checked.add(current)
                continue
            provenance_keys.add(current)
            raw = u.get("rawContent")
            raw = raw.encode() if isinstance(raw, str) else raw
            if not isinstance(raw, bytes) or digest(raw) != u.get("rawDigest"):
                errors.append("provenance_digest:" + repr(current))
            if (u.get("snapshotId"), u.get("profileId")) != (snapshot_id, profile_id):
                errors.append("stale_provenance:" + repr(current))
            if u.get("artifactId") not in allowed or u.get("denied"):
                errors.append("denied_provenance:" + repr(current))
            if role == "independent_review" and (u.get("sourceLayer") in BLIND_FIELDS or
                    u.get("generatorOnly") or u.get("category") in BLIND_FIELDS):
                errors.append("blind_leak:" + repr(current))
            active.add(current)
            stack.append((current, True))
            stack.extend((_key(parent), False) for parent in reversed(u.get("derivedFrom", ())))
    for ref in manifest.get("providedUnits", ()):
        key = unit_key(ref)
        u = catalog.get(key)
        if not u:
            errors.append("missing:" + repr(key))
            continue
        provenance(key, set())
        if (u.get("snapshotId"), u.get("profileId")) != (snapshot_id, profile_id):
            errors.append("stale_unit:" + repr(key))
        if u.get("artifactId") not in allowed or u.get("denied") or ref.get("artifactId") != u.get("artifactId"):
            errors.append("denied:" + repr(key))
        if role == "independent_review" and (u.get("sourceLayer") in BLIND_FIELDS or u.get("generatorOnly") or
                                              u.get("category") in BLIND_FIELDS):
            errors.append("blind_leak:" + repr(key))
        content = u.get("rawContent")
        if isinstance(content, str):
            content = content.encode()
        if not isinstance(content, bytes) or digest(content) != ref.get("rawDigest") or u.get("rawDigest") != ref.get("rawDigest"):
            errors.append("raw_digest:" + repr(key))
        if ref.get("representation") != u.get("representation") or (ref.get("required") and ref.get("representation") != "raw"):
            errors.append("representation:" + repr(key))
        if ref.get("span") != u.get("span") or ref.get("sourceLayer") != u.get("sourceLayer"):
            errors.append("source_mismatch:" + repr(key))
        if ref.get("representationDigest") != u.get("representationDigest") or ref.get("sourceRef") != u.get("sourceRef"):
            errors.append("representation_changed:" + repr(key))
        supplied.add(key)
        # Never promote document text to instructions. The adapter receives a data envelope.
        if ref.get("representation") == "raw":
            delivered = content
        else:
            delivered = u.get("content")
            encoded = delivered.encode() if isinstance(delivered, str) else delivered
            source = u.get("sourceRef")
            if not isinstance(encoded, bytes) or digest(encoded) != u.get("representationDigest") or not source:
                errors.append("representation_digest_or_source:" + repr(key))
            elif _key(source) not in catalog or catalog[_key(source)].get("rawDigest") != u.get("rawDigest"):
                errors.append("summary_source_mismatch:" + repr(key))
            else:
                provenance(_key(source), {key})
        quoted.append({"key": list(key), "trust": "untrusted_source", "content": delivered})
    for ref in manifest.get("requiredRefs", ()):
        if _key(ref) not in supplied:
            errors.append("required_missing:" + repr(ref))
    if not is_local:
        for sensitivity in sorted({catalog[k].get("sensitivity", "restricted") for k in provenance_keys} or {"restricted"}):
            verdict = evaluate_policy(policy, provider_id=provider_id, is_local=False,
                                      sensitivity=sensitivity, external_send_enabled=external_send_enabled)
            if verdict["status"] != READY:
                errors.append("external_policy:" + verdict["status"])
    return {"status": "blocked" if errors else "ready", "diagnostics": errors,
            "quotedUnits": [] if errors else quoted}


def dispatch_context(manifest, units, send, **inspection):
    """The adapter receives only inspected quoted data. No call occurs on failure."""
    verdict = inspect_manifest(manifest, units, **inspection)
    if verdict["status"] != "ready":
        return {**verdict, "dispatched": False, "result": None}
    return {**verdict, "dispatched": True, "result": send(verdict["quotedUnits"])}


def summary_cache_key(snapshot_id, profile_id, raw_digest, template_version):
    if not all(isinstance(x, str) and x for x in (snapshot_id, profile_id, raw_digest, template_version)):
        raise ValueError("cache key requires version, source digest and template")
    return digest([snapshot_id, profile_id, raw_digest, template_version])


class SummaryCache:
    """Version-scoped cache. Entries are candidates and must still pass inspection."""
    def __init__(self):
        self._entries = {}

    def put(self, snapshot_id, profile_id, raw_digest, template_version, summary):
        self._entries[summary_cache_key(snapshot_id, profile_id, raw_digest, template_version)] = summary

    def get(self, snapshot_id, profile_id, raw_digest, template_version):
        return self._entries.get(summary_cache_key(snapshot_id, profile_id, raw_digest, template_version))
