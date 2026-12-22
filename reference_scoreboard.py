"""Independence, staleness and cross-reference checks for manually registered reference models (docs/64 9.3)."""

UNKNOWN = "unknown"


def _digests(value):
    return {d for d in value if isinstance(d, str) and d} if isinstance(value, list) else set()


def assess_independence(model, rtl_digests):
    """Return the same-error risk of a reference model; never claims confirmed independence."""
    reasons = []
    shared = _digests(model.get("sharedImplementationDigests")) & _digests(rtl_digests)
    if shared:
        reasons.append("shares implementation with RTL: " + ", ".join(sorted(shared)))
    if model.get("derivedFromDut") is True:
        reasons.append("expected values derived from DUT output")
    if model.get("rtlDependencies"):
        reasons.append("depends on RTL: " + ", ".join(map(str, model["rtlDependencies"])))
    if reasons:
        return dict(status="risk", independentOracle=False, reasons=reasons)
    recorded = ("sharedImplementationDigests", "derivedFromDut", "rtlDependencies")
    missing = [k for k in recorded if k not in model]
    if missing:
        return dict(status=UNKNOWN, independentOracle=False,
                    reasons=["independence not recorded: " + ", ".join(missing)])
    return dict(status="no_recorded_dependency", independentOracle=False,
                reasons=["no dependency recorded; review still required"])


def classify_evidence(evidence, model, snapshot_id, profile_id):
    """Decide whether run evidence counts for the current model version, snapshot and profile."""
    if evidence.get("demo") or evidence.get("status") in (None, "not_run"):
        return dict(state="excluded", reason="not-run or demo evidence is not a result")
    if evidence.get("snapshotId") != snapshot_id or evidence.get("profileId") != profile_id:
        return dict(state="excluded", reason="different snapshot or profile")
    seen = evidence.get("modelVersionDigest")
    if not seen or not model.get("versionDigest"):
        return dict(state=UNKNOWN, reason="model version not recorded")
    if seen != model["versionDigest"]:
        return dict(state="stale", reason="model version changed", kept=True)
    return dict(state="current", reason="")


def cross_references(entries):
    """Link formula, monitor, scoreboard and expected/actual transactions in both directions."""
    ids = {e["id"] for e in entries}
    links, dangling = {i: set() for i in ids}, []
    for e in entries:
        for ref in e.get("refs", []):
            if ref in ids:
                links[e["id"]].add(ref)
                links[ref].add(e["id"])
            else:
                dangling.append(dict(source=e["id"], ref=ref))
    return dict(links={k: sorted(v) for k, v in links.items()}, dangling=dangling)


def runner_decision(runner):
    """Model auto-execution is deferred: only a later-phase, explicitly permitted runner may run."""
    if not isinstance(runner, dict) or runner.get("permitted") is not True:
        return dict(allowed=False, reason="no permitted runner")
    if runner.get("phase") != "later":
        return dict(allowed=False, reason="automatic execution is not in MVP scope")
    return dict(allowed=True, reason="")
