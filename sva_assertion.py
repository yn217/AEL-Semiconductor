"""SVA assertion result evaluation (docs/59 9.3). Pure functions; no tool execution."""

KINDS = ("assert", "assume", "cover")
COUNTS = ("attemptCount", "nonvacuousPassCount", "vacuousCount", "failCount", "disabledCount", "pendingCount")


def _unknown(reason, **extra):
    return dict(status="unknown", reason=reason, **extra)


def evaluate_assertion(instance, summary=None, snapshot=None, profile=None):
    """Classify one AssertionInstance with its AttemptSummary. Returns status plus separate flags."""
    kind = instance.get("kind")
    base = dict(instanceRef=instance.get("instanceRef"), kind=kind, autoPass=False)
    if kind not in KINDS:
        return dict(base, **_unknown("unsupported_kind"))
    if summary is None:
        return dict(base, status="not_run", reason="no_attempt_summary")
    if summary.get("assertionInstanceRef") != instance.get("instanceRef"):
        return dict(base, **_unknown("instance_mismatch"))
    if (snapshot is not None and summary.get("snapshot") != snapshot) or \
       (profile is not None and (summary.get("profileId") or instance.get("profileId")) != profile):
        return dict(base, **_unknown("snapshot_or_profile_mismatch"))
    counts = {k: summary.get(k) for k in COUNTS}
    flags = dict(counts=counts, unknownCounts=[k for k, v in counts.items() if v is None])
    if any(v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < 0) for v in counts.values()):
        return dict(base, **_unknown("invalid_count"), **flags)
    attempts, good, vac, fail, dis, pend = (counts[k] for k in COUNTS)
    if kind == "assume":
        # constraint: never reported as an assert pass/fail result
        if fail is None:
            return dict(base, **_unknown("statistics_unknown"), **flags)
        return dict(base, status="constraint_violated" if fail else "constraint_checked", **flags)
    if kind == "cover":
        if fail:
            return dict(base, **_unknown("cover_fail_count_unexpected"), **flags)
        if good:
            return dict(base, status="covered", **flags)
        if good is None or pend is None:
            return dict(base, **_unknown("cover_statistics_unknown"), **flags)
        return dict(base, status="pending" if pend else "not_covered", **flags)
    if fail:
        return dict(base, status="failed", **flags)
    if attempts == 0:
        return dict(base, status="attempt0", **flags)
    if pend:
        return dict(base, status="pending", **flags)
    if None in (attempts, good, vac, fail, dis, pend):
        return dict(base, **_unknown("statistics_unknown"), **flags)
    if dis == attempts:
        return dict(base, status="disabled", **flags)
    if good == 0:
        return dict(base, status="vacuous_only", **flags)
    return dict(base, status="nonvacuous_pass", **flags)


def evaluate_checkpoint(checkpoint, results, aggregation_rule=None):
    """checkpoint: {id, needs:{antecedent,observation,completion}, remainingObligations:[...]}.
    results: outputs of evaluate_assertion. Multiple asserts aggregate only under an approved rule."""
    needs = checkpoint.get("needs") or {}
    out = dict(checkpointId=checkpoint.get("id"), autoPass=False,
               remainingObligations=list(checkpoint.get("remainingObligations") or []))
    asserts = [r for r in results if r.get("kind") == "assert"]
    out["ignoredNonAssert"] = [r.get("instanceRef") for r in results if r.get("kind") != "assert"]
    if not asserts:
        return dict(out, **_unknown("no_assert_evidence"))
    missing = [k for k in ("antecedent", "observation", "completion") if k not in needs]
    if missing:
        return dict(out, **_unknown("checkpoint_needs_undefined", missing=missing))
    per = [(r["instanceRef"], r["status"]) for r in asserts]
    if len(asserts) > 1 and not (aggregation_rule or {}).get("approved"):
        return dict(out, **_unknown("aggregation_rule_not_approved"), perAssertion=per)
    statuses = [r["status"] for r in asserts]
    if "failed" in statuses:
        status = "failed"
    elif all(s == "nonvacuous_pass" for s in statuses):
        status = "partial" if out["remainingObligations"] else "supported"
    elif "unknown" in statuses:
        status = "unknown"
    else:
        status = next(s for s in statuses if s != "nonvacuous_pass")
    return dict(out, status=status, perAssertion=per)
