"""Allowlisted read-only entry points for explicit engineering candidate inputs."""


def evaluate_preview(kind, data, snapshot, profile):
    if not isinstance(data, dict) or data.get("snapshotId") != snapshot or data.get("profileId") != profile:
        raise ValueError("preview scope must match the current snapshot and profile")
    p = data.get("input")
    if not isinstance(p, dict):
        raise ValueError("preview input required")
    if kind == "gap":
        from sael.analysis.gap_refutation import refute
        bound = p.get("bound", 10000)
        if type(bound) is not int or not 1 <= bound <= 10000:
            raise ValueError("invalid search bound")
        if len(p["obligation"].get("requiredCheckpoints", [])) > 32:
            raise ValueError("too many required checkpoints")
        result = refute(p["obligation"], p["checkpoints"], bound=bound)
    elif kind == "reachability":
        from sael.analysis.reachability_closure_preview import reach_with_closure
        task = p["task"]
        if (type(task.get("resourceLimit")) is not int or not 1 <= task["resourceLimit"] <= 10000
                or type(task.get("timeoutMs")) is not int or not 1 <= task["timeoutMs"] <= 2000
                or type(task.get("bound")) is not int or not 0 <= task["bound"] <= 32):
            raise ValueError("invalid bounded solver budget")
        result = reach_with_closure(task, p["expressions"], p["models"])
    elif kind == "two_cycle":
        from sael.combination.two_cycle_cases import two_cycle_cases
        scope = p["scope"]
        if scope.get("snapshotId") != snapshot or scope.get("profileId") != profile:
            raise ValueError("sequence scope differs")
        result = two_cycle_cases(p["events"], scope, p["first"], p["second"], p["prefixes"],
            max_edges=p.get("maxEdges", 32), cursor=p.get("cursor", 0), limit=min(p.get("limit", 100), 100))
    elif kind == "ip_integration":
        from sael.core.ip_integration_review import review_integration
        binding = p["binding"]
        if binding.get("snapshot") != snapshot or binding.get("profile") != profile:
            raise ValueError("binding scope differs")
        result = review_integration(binding, p["endpoints"], p.get("dependencies", ()))
    elif kind == "checker":
        from sael.analysis.checker_observation_preview import assess_observations
        if any(p["specification"].get(k) != v for k, v in (("snapshotId", snapshot), ("profileId", profile))):
            raise ValueError("checker scope differs")
        result = assess_observations(p["case"], p["checker"], p["specification"], p["binding"])
    elif kind == "stimulus":
        from sael.analysis.stimulus_event_preview import match_events
        result = match_events(p["plan"], p["observations"], p["manifest"])
    elif kind == "drain":
        from sael.review.transaction_drain_audit import audit_drain
        result = audit_drain(p["events"], contract=p["contract"], window=p["window"],
                             test_status=p.get("testStatus"))
    elif kind == "policy":
        from sael.ai.ai_policy_gate import evaluate_policy
        # Preview cannot enable external transmission or invoke a provider.
        result = evaluate_policy(p.get("policy"), provider_id=p.get("providerId"),
                                 is_local=p.get("isLocal"), sensitivity=p.get("sensitivity"),
                                 external_send_enabled=False)
    else:
        raise ValueError("unsupported preview kind")
    return dict(kind=kind, result=result, candidateOnly=True)
