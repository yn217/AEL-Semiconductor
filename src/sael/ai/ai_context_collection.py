"""Deterministic, version-pinned context collection and pre-dispatch inspection.

Units are supplied by the caller's authorized source index. Document text is
always data. Collection does not approve candidates or invoke a provider.
"""
from collections import deque
from hashlib import sha256
import json

from ai_policy_gate import evaluate_policy, READY
from ai_provider_adapter import check_send, policy_from_dict

ORDER = ("target", "acceptance", "common", "reference", "exception", "term",
         "hierarchy", "pattern", "rtl")
REASONS = {"missing", "denied", "budget", "unsupported", "not_relevant"}
REPRESENTATIONS = {"raw", "summary", "structured"}
BLIND_FIELDS = {"conclusion", "confidence", "candidateBody", "candidateText", "generatorConclusion",
                "generatorConfidence", "candidate", "candidates", "candidate_body",
                "generator_conclusion", "generator_confidence"}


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


def search_context(query, units, *, snapshot_id, profile_id, artifact_scope, allowlist,
                   role="generation", limit=50):
    """Search authorized raw units and return references plus a reproducible audit.

    Counts describe matching authorized units. Filter counts describe units
    excluded before searching, so denied text is never inspected.
    """
    if not isinstance(query, str) or not query.strip() or type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("nonempty query and limit between 1 and 200 required")
    if not snapshot_id or not profile_id:
        raise ValueError("snapshot and profile required")
    scope, allowed = set(artifact_scope), set(allowlist)
    if not all(isinstance(a, str) and a for a in scope | allowed):
        raise ValueError("artifact IDs required")
    filtered, matches, seen = {}, [], set()
    needle = query.strip().casefold()
    for unit in units:
        if unit.get("artifactId") not in scope:
            continue
        key = _key((unit.get("unitId"), unit.get("scopeKey")))
        if key in seen:
            raise ValueError("duplicate scoped unit")
        seen.add(key)
        reason = None
        if unit.get("artifactId") not in allowed or unit.get("denied") is True:
            reason = "denied"
        elif role == "independent_review" and (unit.get("sourceLayer") in BLIND_FIELDS or
                unit.get("generatorOnly") is True or unit.get("category") in BLIND_FIELDS):
            reason = "denied"
        elif (unit.get("snapshotId"), unit.get("profileId")) != (snapshot_id, profile_id):
            reason = "stale"
        elif unit.get("representation") != "raw":
            reason = "unsupported"
        else:
            raw = unit.get("rawContent")
            raw = raw.encode() if isinstance(raw, str) else raw
            if not isinstance(raw, bytes) or digest(raw) != unit.get("rawDigest"):
                reason = "digest"
            else:
                try:
                    if needle in raw.decode("utf8").casefold():
                        matches.append(key)
                except UnicodeDecodeError:
                    reason = "unsupported"
        if reason:
            filtered[reason] = filtered.get(reason, 0) + 1
    matches.sort()
    audit = dict(query=query, artifactScope=sorted(scope), candidateCount=len(matches),
                 excludedBeforeSearch=filtered, omittedByLimit=max(0, len(matches) - limit))
    return dict(refs=[list(key) for key in matches[:limit]], audit=audit)


def collect_searched_context(*, query, artifact_scope, search_limit=50, **collection):
    """Attach search results as optional references to the requested targets."""
    artifact_scope = tuple(artifact_scope)
    search = search_context(query, collection["units"], snapshot_id=collection["snapshot_id"],
                            profile_id=collection["profile_id"], artifact_scope=artifact_scope,
                            allowlist=collection["allowlist"], role=collection.get("role", "generation"),
                            limit=search_limit)
    dependencies = list(collection.get("dependencies", ()))
    for target in collection["targets"]:
        for ref in search["refs"]:
            dependencies.append({"from": target, "to": ref, "required": False})
    searches = list(collection.get("searches", ())) + [search["audit"]]
    result = collect_context(**dict(collection, dependencies=dependencies, searches=searches,
                                    search_scope=sorted(set(artifact_scope))))
    if search["audit"]["omittedByLimit"]:
        # Search truncation remains visible even when every selected unit fits.
        for manifest in [result["parent"], *result["children"]]:
            if manifest["status"] == "ready":
                manifest["status"] = "partial"
                manifest.pop("id")
                manifest.pop("digest")
                manifest["id"] = "CTX-" + digest(manifest)[:24]
                manifest["digest"] = manifest_digest(manifest)
        if result["status"] == "ready":
            result["status"] = "partial"
    return result


def collect_context(*, task_id, snapshot_id, profile_id, targets, units, dependencies,
                    allowlist, token_budget, template_version, role="generation", searches=(),
                    search_scope=None):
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
    searches = list(searches)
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
             "searchScope": search_scope if search_scope is not None else [list(k) for k in group],
             "candidateCount": sum(key in catalog for key in visited),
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


def _inspect_manifest(manifest, units, *, snapshot_id, profile_id, allowlist, role,
                     provider_id=None, is_local=True, policy=None, send_policy=None, external_send_enabled=False):
    """Validate current source bytes and authorization immediately before delivery."""
    errors, quoted = [], []
    if manifest.get("digest") != manifest_digest(manifest):
        errors.append("manifest_digest")
    if (manifest.get("snapshotId"), manifest.get("profileId")) != (snapshot_id, profile_id):
        errors.append("stale")
    if manifest.get("role") != role:
        errors.append("role_mismatch")
    if manifest.get("status") not in ("ready", "partial"):
        errors.append("blocked_manifest")
    if role == "independent_review":
        # Check the manifest itself as well as the source provenance. A caller
        # must not smuggle generator conclusions in additional metadata.
        pending = [(manifest, "")]
        while pending:
            value, path = pending.pop()
            if isinstance(value, dict):
                for key, item in value.items():
                    if key in BLIND_FIELDS:
                        errors.append("blind_manifest:" + path + "/" + key)
                    pending.append((item, path + "/" + str(key)))
            elif isinstance(value, list):
                pending.extend((item, path + "/" + str(i)) for i, item in enumerate(value))
    catalog = {}
    for unit in units:
        key = unit_key(unit)
        if key in catalog:
            errors.append("duplicate_unit:" + repr(key))
        catalog[key] = unit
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
        # The work policy and the provider's artifact send policy are separate
        # approvals. Both must permit the exact material about to be sent.
        try:
            send_rules = policy_from_dict(send_policy) if isinstance(send_policy, dict) else send_policy
            items = [{"artifactId": catalog[k].get("artifactId"),
                      "classification": catalog[k].get("classification")} for k in sorted(provenance_keys)]
            decision = check_send(send_rules, {"providerId": provider_id, "locality": "remote"}, items)
            if decision["status"] != "allow":
                errors.extend("send_policy:" + reason for reason in decision["reasons"])
        except (ValueError, TypeError, AttributeError):
            errors.append("send_policy:invalid")
    return {"status": "blocked" if errors else "ready", "diagnostics": errors,
            "quotedUnits": [] if errors else quoted}


def inspect_manifest(manifest, units, *, snapshot_id, profile_id, allowlist, role,
                     provider_id=None, is_local=True, policy=None, send_policy=None, external_send_enabled=False):
    """Reject malformed manifests and source records before an adapter can receive data."""
    try:
        return _inspect_manifest(manifest, units, snapshot_id=snapshot_id, profile_id=profile_id,
                                 allowlist=allowlist, role=role, provider_id=provider_id,
                                 is_local=is_local, policy=policy, send_policy=send_policy,
                                 external_send_enabled=external_send_enabled)
    except (KeyError, TypeError, ValueError, AttributeError):
        return {"status": "blocked", "diagnostics": ["invalid_manifest_or_source"], "quotedUnits": []}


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
