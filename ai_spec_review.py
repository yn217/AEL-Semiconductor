"""ReviewPlan, ReviewTargetKey and the review rule library (docs/80 7.1).

Core issues every target key; a model never enumerates targets. Facts docs/80
and docs/26 do not state (applicability, materials, method, completion for the
auxiliary rules) are recorded as "unknown", never guessed.
"""
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = Path(__file__).resolve().parent / "schemas/ai-spec-review-candidate.schema.json"
UNKNOWN = "unknown"
_SPEC = "仕様原文"


def _sr(n, title, methods):
    return {"id": "SR-%02d" % n, "origin": "doc26", "title": title, "applicability": UNKNOWN,
            "requiredMaterials": [_SPEC], "methods": methods,
            "completion": "docs/26 SR-%02d の確認結果を保存" % n}


def _aux(code, title):
    return {"id": "AUX-" + code, "origin": "doc80-auxiliary", "title": title,
            "applicability": UNKNOWN, "requiredMaterials": [UNKNOWN],
            "methods": [UNKNOWN], "completion": UNKNOWN}


# Methods follow the docs/26 SR table (人=human, AI=model, 型/参照/形式/時点=deterministic).
RULES = [
    _sr(1, "規範要求と説明の区別", ["human"]),
    _sr(2, "独立判定可能な要求粒度", ["human", "model"]),
    _sr(3, "曖昧な「適切」「速い」「必要時」等", ["model"]),
    _sr(4, "条件・例外・同時イベント・優先順位", ["human", "model"]),
    _sr(5, "信号名、方向、幅、単位、domain", ["deterministic", "human"]),
    _sr(6, "reset/初期状態/解除直後", ["deterministic", "human"]),
    _sr(7, "正常/異常/未定義/対象外", ["human"]),
    _sr(8, "サイクル、sample/post-update、latency", ["deterministic", "human"]),
    _sr(9, "構成、合法parameter、依存IP", ["deterministic"]),
    _sr(10, "他要求との矛盾、抜け漏れ候補", ["human", "model"]),
    _sr(11, "受入条件と観測点の記述", ["deterministic", "human"]),
    _sr(12, "設計判断の代替案/理由", ["human"]),
    _aux("TOTALITY", "条件の全域/排他"),
    _aux("PRECEDENCE", "明示優先"),
    _aux("RETENTION", "保持"),
    _aux("MULTIUPDATE", "複数更新"),
    _aux("ORDER", "順序/overlap"),
    _aux("RESOURCE", "資源同一性"),
    _aux("INTERVENTION", "reset/error介入"),
    _aux("CONFIG", "構成端点"),
    _aux("TIMING", "時間/観測"),
]


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf8")


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


@lru_cache(maxsize=1)
def _defs():
    return json.loads(SCHEMA.read_text("utf8"))["$defs"]


def _errors(name, value):
    validator = Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": _defs()})
    return [e.message for e in validator.iter_errors(value)]


def validate_library(rules=RULES):
    errors = []
    seen = set()
    for rule in rules:
        errors += ["%s: %s" % (rule.get("id"), m) for m in _errors("reviewRule", rule)]
        if rule.get("id") in seen:
            errors.append("duplicate rule " + str(rule.get("id")))
        seen.add(rule.get("id"))
    missing = {"SR-%02d" % n for n in range(1, 13)} - seen
    if missing:
        errors.append("missing " + ",".join(sorted(missing)))
    return errors


def rule_set_version(rules=RULES):
    errors = validate_library(rules)
    if errors:
        raise ValueError("; ".join(errors))
    return digest(sorted(rules, key=lambda r: r["id"]))


def scope_digest(snapshot_id, profile_id, source_unit_refs, requirement_refs, case_refs, version):
    return digest({"snapshotId": snapshot_id, "profileId": profile_id,
                   "sourceUnitRefs": sorted(source_unit_refs),
                   "requirementRefs": sorted(requirement_refs),
                   "caseRefs": sorted(case_refs), "ruleSetVersion": version})


def build_plan(snapshot_id, profile_id, source_unit_refs, requirement_refs, case_refs=(), rules=RULES):
    version = rule_set_version(rules)
    parts = [sorted(set(source_unit_refs)), sorted(set(requirement_refs)), sorted(set(case_refs))]
    scope = scope_digest(snapshot_id, profile_id, *parts, version)
    plan = {"id": "RP-" + scope[:16], "snapshotId": snapshot_id, "profileId": profile_id,
            "sourceUnitRefs": parts[0], "requirementRefs": parts[1], "caseRefs": parts[2],
            "ruleSetVersion": version, "scopeDigest": scope}
    errors = validate_plan(plan, rules)
    if errors:
        raise ValueError("; ".join(errors))
    return plan


def validate_plan(plan, rules=RULES):
    errors = _errors("reviewPlan", plan)
    if errors:
        return errors
    if plan["ruleSetVersion"] != rule_set_version(rules):
        errors.append("ruleSetVersion does not match the rule library")
    expected = scope_digest(plan["snapshotId"], plan["profileId"], plan["sourceUnitRefs"],
                            plan["requirementRefs"], plan["caseRefs"], plan["ruleSetVersion"])
    if plan["scopeDigest"] != expected:
        errors.append("scopeDigest does not match plan scope")
    return errors


def issue_target_keys(plan, rules=RULES, applicability=None, case_scoped_rules=()):
    """Core-issued keys: target x rule x profile (x case when the rule is case scoped).

    applicability maps (targetId, ruleId) to applicable/not_applicable; anything
    absent is "unknown" and still gets a key so nothing is silently dropped.
    """
    errors = validate_plan(plan, rules)
    if errors:
        raise ValueError("; ".join(errors))
    applicability = applicability or {}
    scoped = set(case_scoped_rules)
    unknown_rules = scoped - {r["id"] for r in rules}
    if unknown_rules:
        raise ValueError("unknown case-scoped rules: " + ",".join(sorted(unknown_rules)))
    if scoped and not plan["caseRefs"]:
        raise ValueError("case-scoped rules require caseRefs")
    keys = []
    for target in plan["sourceUnitRefs"] + plan["requirementRefs"]:
        for rule in sorted(rules, key=lambda r: r["id"]):
            state = applicability.get((target, rule["id"]), UNKNOWN)
            if state not in ("applicable", "not_applicable", UNKNOWN):
                raise ValueError("invalid applicability " + repr(state))
            for case in (plan["caseRefs"] if rule["id"] in scoped else [None]):
                key = {"planId": plan["id"], "targetId": target, "ruleId": rule["id"],
                       "profileId": plan["profileId"], "applicability": state}
                if case is not None:
                    key["caseRef"] = case
                key["keyId"] = digest({k: v for k, v in key.items() if k != "applicability"})
                keys.append(key)
    return keys


def accept_model_key(key, issued):
    """A key proposed by a model is accepted only if Core issued it."""
    issued_ids = {k["keyId"] for k in issued}
    return not _errors("reviewTargetKey", key) and key["keyId"] in issued_ids


def reusable(prior, plan):
    """A prior judgement is reused only under the identical rule set and scope."""
    return all(prior.get(k) == plan[k] for k in ("snapshotId", "profileId", "ruleSetVersion", "scopeDigest"))
