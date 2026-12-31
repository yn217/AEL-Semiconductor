"""ContextManifest collection order (docs/86 section 7.1) and inspection (section 7.2)."""
import hashlib
import heapq
import json
from datetime import datetime, timezone

# 対象原文と受入条件は同一段階、参照先と例外も同一段階として扱う。
_RANK = {
    "target_source": 0, "acceptance": 0, "chapter_rules": 1,
    "references": 2, "exceptions": 2, "terms": 3, "structure": 4,
    "existing_patterns": 5, "rtl": 6,
}


def _rank(layer):
    return _RANK.get(layer)


def _span_key(span):
    if isinstance(span, (list, tuple)) and len(span) == 2 and all(isinstance(v, int) for v in span):
        return tuple(span)
    return (0, 0)


def _sort_key(unit):
    return (_rank(unit.get("sourceLayer")), str(unit.get("artifactId", "")),
            _span_key(unit.get("span")), str(unit.get("unitId", "")))


def _omit(unit, reason, detail=None):
    item = {"unitId": unit.get("unitId"), "reason": reason, "required": bool(unit.get("required"))}
    if detail:
        item["detail"] = detail
    return item


def _expand_references(candidates, by_id, visited, omitted):
    """Follow refs in deterministic order; each unit is visited once (cycle-safe)."""
    result = []
    queue = [(_sort_key(unit), unit["unitId"]) for unit in candidates]
    heapq.heapify(queue)
    queued = {uid for _, uid in queue}
    done = set()
    while queue:
        _, uid = heapq.heappop(queue)
        queued.discard(uid)
        if uid in done:
            continue
        unit = by_id[uid]
        done.add(uid)
        visited.add(uid)
        result.append(unit)
        for ref in sorted(unit.get("refs") or ()):
            if ref in visited:
                continue
            target = by_id.get(ref)
            if target is None:
                omitted.append({"unitId": ref, "reason": "missing",
                                "required": False, "detail": f"referenced by {uid}"})
                visited.add(ref)
            elif ref in queued or ref in done:
                continue
            else:
                heapq.heappush(queue, (_sort_key(target), ref))
                queued.add(ref)
    return result


def _select(units, allowlist, budget):
    by_id, omitted, visited, candidates = {}, [], set(), []
    for unit in units:
        uid = unit.get("unitId")
        if uid is None or uid in by_id:
            omitted.append(_omit(unit, "unsupported", "missing or duplicate unitId"))
            continue
        by_id[uid] = unit
    # A reference is a discovery edge. Only explicitly required units consume
    # the mandatory budget. Optional references may be omitted and reported.
    for uid in sorted(by_id):
        unit = by_id[uid]
        if _rank(unit.get("sourceLayer")) is None:
            omitted.append(_omit(unit, "unsupported", "unknown sourceLayer"))
        elif allowlist is not None and unit.get("artifactId") not in allowlist:
            omitted.append(_omit(unit, "denied", "artifact not in allowlist"))
        elif not isinstance(unit.get("tokens"), int) or unit["tokens"] < 0:
            omitted.append(_omit(unit, "unsupported", "token estimate unknown"))
        elif unit.get("relevant") is False and not unit.get("required"):
            omitted.append(_omit(unit, "not_relevant"))
        else:
            candidates.append(unit)
            continue
        visited.add(uid)
        del by_id[uid]
    ordered = sorted(_expand_references(candidates, by_id, visited, omitted), key=_sort_key)
    required_total = sum(u["tokens"] for u in ordered if u.get("required"))
    incomplete = any(o.get("required") for o in omitted)
    if required_total > budget or incomplete:
        return {"provided": [], "omitted": omitted, "visited": sorted(visited),
                "estimatedTokens": 0, "requiredTokens": required_total, "overBudget": True,
                "incomplete": incomplete}
    used, provided = required_total, []
    for unit in ordered:
        if unit.get("required"):
            provided.append(unit)
        elif used + unit["tokens"] <= budget:
            provided.append(unit)
            used += unit["tokens"]
        else:
            omitted.append(_omit(unit, "budget"))
    return {"provided": provided, "omitted": omitted, "visited": sorted(visited),
            "estimatedTokens": used, "requiredTokens": required_total, "overBudget": False}


def _manifest(target_keys, selected, status, queries, candidate_count, budget, version, reason=None):
    provided = [{"unitId": u["unitId"], "artifactId": u.get("artifactId"), "span": u.get("span"),
                 "rawDigest": u.get("rawDigest"), "representation": u.get("representation", "raw"),
                 "sourceLayer": u.get("sourceLayer"), "required": bool(u.get("required"))}
                for u in selected["provided"]]
    out = {"snapshotId": version[0], "profileId": version[1],
           "targetKeys": list(target_keys), "status": status, "providedUnits": provided,
           "omittedUnits": selected["omitted"], "visited": selected["visited"],
           "searchQueries": list(queries), "candidateCount": candidate_count,
           "tokenBudget": budget, "estimatedTokens": selected["estimatedTokens"]}
    if reason:
        out["reason"] = reason
    return out


def collect_context(target_keys, units, *, token_budget, snapshot_id=None, profile_id=None,
                    artifact_allowlist=None, search_queries=()):
    """Select units in the section 7.1 order. Returns {"status", "manifests"}.

    status: ready (one manifest) / split (one manifest per target) / blocked
    (required units exceed the budget and cannot be split further). Required
    units are never truncated. A unit may carry targetKey to bind it to one
    target; units without it are shared by every target.
    """
    if type(token_budget) is not int or token_budget < 0:
        raise ValueError("token_budget must be a nonnegative integer")
    targets = sorted(set(target_keys))
    allow = None if artifact_allowlist is None else set(artifact_allowlist)
    version = (snapshot_id, profile_id)
    units = list(units)
    first = _select(units, allow, token_budget)
    if not first["overBudget"]:
        return {"status": "ready",
                "manifests": [_manifest(targets, first, "ready", search_queries, len(units), token_budget,
                                        version)]}
    if len(targets) <= 1:
        return {"status": "blocked", "manifests": [_manifest(
            targets, first, "blocked", search_queries, len(units), token_budget, version,
            "required material unavailable" if first.get("incomplete") else
            "required units exceed token budget and cannot be split")]}
    manifests = []
    for target in targets:
        subset = [u for u in units if u.get("targetKey") in (None, target)]
        part = _select(subset, allow, token_budget)
        if part["overBudget"]:
            manifests.append(_manifest([target], part, "blocked", search_queries, len(subset), token_budget,
                                       version, "required material unavailable" if part.get("incomplete") else
                                       "required units exceed token budget for this target"))
        else:
            manifests.append(_manifest([target], part, "ready", search_queries, len(subset), token_budget,
                                       version))
    status = "blocked" if any(m["status"] == "blocked" for m in manifests) else "split"
    return {"status": status, "manifests": manifests}


REVIEW_FORBIDDEN_KEYS = {"conclusion", "confidence", "candidate", "candidates", "candidateText", "candidateBody"}


def span_digest(text, span):
    start, end = span
    return hashlib.sha256(text[start:end].encode("utf-8")).hexdigest()


def _digest_matches(expected, actual):
    return isinstance(expected, str) and expected.removeprefix("sha256:") == actual


def _find(code, unit, detail):
    return {"code": code, "unitId": unit, "detail": detail}


def quote_untrusted(text):
    """Wrap document text so instructions inside stay data, never prompt."""
    return {"kind": "quoted_data", "trusted": False, "text": text}


def _walk_keys(value, path=""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key, f"{path}/{key}"
            yield from _walk_keys(item, f"{path}/{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _walk_keys(item, f"{path}/{index}")


def _check_policy(units, artifacts, policy, provider_id, now):
    out = []
    if not policy:
        return [_find("external_policy_missing", None, "external send requires a policy")]
    if policy.get("allowExternal") is not True:
        out.append(_find("external_not_allowed", None, "policy.allowExternal is not true"))
    expires = policy.get("expiresAt")
    if not expires:
        out.append(_find("policy_expiry_unknown", None, "policy has no expiresAt"))
    else:
        limit = datetime.fromisoformat(expires.replace("Z", "+00:00"))
        if limit.tzinfo is None or limit <= now:
            out.append(_find("policy_expired", None, expires))
    if provider_id not in (policy.get("allowedProviderIds") or []):
        out.append(_find("provider_not_allowed", None, str(provider_id)))
    allowed = set(policy.get("allowedArtifactIds") or [])
    classes = policy.get("allowedClassification")
    for unit in units:
        aid = unit.get("artifactId")
        if aid not in allowed:
            out.append(_find("artifact_not_in_policy", unit.get("unitId"), str(aid)))
        cls = (artifacts.get(aid) or {}).get("classification")
        if classes is not None and cls not in classes:
            out.append(_find("classification_not_allowed", unit.get("unitId"), str(cls)))
    return out


def inspect_manifest(manifest, *, snapshot_id, profile_id, artifacts, external=False,
                     policy=None, provider_id=None, now=None, independent_review=False):
    """Return {status: pass|blocked|unknown, findings}. Unverifiable items give unknown, never pass."""
    findings, unknown = [], []
    now = now or datetime.now(timezone.utc)
    if manifest.get("snapshotId") != snapshot_id:
        findings.append(_find("snapshot_mismatch", None, str(manifest.get("snapshotId"))))
    if manifest.get("profileId") != profile_id:
        findings.append(_find("profile_mismatch", None, str(manifest.get("profileId"))))
    allowlist = set(manifest.get("artifactAllowlist") or [])
    units = manifest.get("providedUnits") or []
    for unit in units:
        uid, aid = unit.get("unitId"), unit.get("artifactId")
        if aid not in allowlist:
            findings.append(_find("allowlist_violation", uid, str(aid)))
        if unit.get("representation") == "summary" and not unit.get("sourceRefs"):
            findings.append(_find("summary_without_source", uid, "summary needs original references"))
        artifact = artifacts.get(aid)
        span = unit.get("span")
        valid_span = (isinstance(span, (list, tuple)) and len(span) == 2
                      and all(type(offset) is int for offset in span))
        if not unit.get("rawDigest") or not valid_span:
            findings.append(_find("digest_or_span_missing", uid, "rawDigest and span are required"))
        elif artifact is None or "text" not in artifact:
            unknown.append(_find("digest_unverifiable", uid, "artifact text unavailable"))
        elif not (0 <= span[0] <= span[1] <= len(artifact["text"])):
            findings.append(_find("span_out_of_range", uid, str(list(span))))
        elif not _digest_matches(unit["rawDigest"], span_digest(artifact["text"], span)):
            findings.append(_find("digest_mismatch", uid, str(list(span))))
    if external:
        findings += _check_policy(units, artifacts, policy, provider_id, now)
    if independent_review:
        for key, path in _walk_keys(manifest):
            if key in REVIEW_FORBIDDEN_KEYS:
                findings.append(_find("review_leak", None, path))
    status = "blocked" if findings else "unknown" if unknown else "pass"
    return {"status": status, "findings": findings + unknown}


def summary_cache_key(snapshot_id, profile_id, raw_digests, template_version):
    payload = json.dumps([snapshot_id, profile_id, sorted(raw_digests), template_version], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class SummaryCache:
    def __init__(self):
        self._items = {}

    def put(self, snapshot_id, profile_id, raw_digests, template_version, summary):
        self._items[summary_cache_key(snapshot_id, profile_id, raw_digests, template_version)] = summary

    def get(self, snapshot_id, profile_id, raw_digests, template_version):
        return self._items.get(summary_cache_key(snapshot_id, profile_id, raw_digests, template_version))


def _leaf(scope):
    return str(scope).rsplit(".", 1)[-1]


def detect_scope_conflicts(units, *, claimed_scope, name):
    scopes = {u["scope"] for u in units if u.get("scope") and _leaf(u["scope"]) == name}
    if claimed_scope is None:
        return [_find("scope_ambiguous", None, name)] if len(scopes) > 1 else []
    if claimed_scope not in scopes:
        return [_find("scope_unknown", None, claimed_scope)]
    return []


def check_resume(saved, current):
    versions_match = (all(isinstance(saved.get(k), str) and saved[k].strip()
                          for k in ("snapshotId", "profileId"))
                      and (saved.get("snapshotId"), saved.get("profileId")) ==
                          (current.get("snapshotId"), current.get("profileId")))
    targets = list(saved.get("targets", []))
    done = list(saved.get("done", []))
    remaining = list(saved["remaining"]) if "remaining" in saved else [t for t in targets if t not in done]
    lost = sorted(set(targets) - set(done) - set(remaining))
    if not versions_match:
        status = "version_mismatch"
    elif (set(done) & set(remaining) or len(done) != len(set(done))
          or len(remaining) != len(set(remaining)) or (set(done) | set(remaining)) - set(targets)):
        status = "invalid_partition"
    elif lost:
        status = "target_lost"
    else:
        status = "ok"
    return {"status": status, "done": done, "remaining": remaining, "lost": lost}


def verify_evidence(ref, sources):
    source = sources.get(ref.get("artifactId"))
    if source is None:
        return {"ok": False, "reason": "artifact-missing"}
    if ref.get("digest") != source.get("digest"):
        return {"ok": False, "reason": "version-mismatch"}
    quote = ref.get("quote")
    if not quote or quote not in source.get("text", ""):
        return {"ok": False, "reason": "quote-not-found"}
    return {"ok": True, "reason": None}


def check_exact_span_claim(unit):
    span = unit.get("span")
    valid_span = (isinstance(span, (list, tuple)) and len(span) == 2
                  and all(type(offset) is int for offset in span)
                  and 0 <= span[0] < span[1])
    return {"ok": valid_span and unit.get("representation") == "raw"}


def cache_lookup(cache, key):
    return cache.get(json.dumps(key, sort_keys=True))


def check_review_manifest(manifest):
    return [_find("review_leak", None, path) for key, path in _walk_keys(manifest)
            if key in REVIEW_FORBIDDEN_KEYS]


# Scope-aware collection for indexed sources. The original manifest API above
# remains available for callers with preselected, globally unique unit IDs.
from ai_context_collection import (
    collect_context as collect_scoped_context,
    inspect_manifest as inspect_scoped_manifest,
    dispatch_context as dispatch_scoped_context,
)
