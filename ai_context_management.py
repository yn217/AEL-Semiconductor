"""ContextManifest inspection (docs/86 section 7.2)."""
import hashlib
import json
from datetime import datetime, timezone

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
        valid_span = isinstance(span, (list, tuple)) and len(span) == 2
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
