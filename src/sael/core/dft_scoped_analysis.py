"""Scoped candidate analysis for docs/49 §9.2. No approval or execution is implied."""
from sael.core import dft_contract as rules


def _unknown(code):
    return dict(status="unknown", findings=[], unknowns=[dict(code=code)])


def analyze_dft(observation, *, snapshot, profile):
    """Evaluate supplied observations only under their explicitly pinned scope.

    modeSwitch identifies the functional and test records by ID. Expectations
    are supplied independently of execution results and coverage reports.
    """
    names = ("modeExclusion", "clockReset", "scanPhases", "memoryAssignment",
             "memoryExpectations", "coverage")
    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile)):
        return dict(status="unknown", checks={n: _unknown("SCOPE_REQUIRED") for n in names})
    if not isinstance(observation, dict) or not all(
        isinstance(observation.get(k), str) and observation[k].strip()
        for k in ("snapshot", "profile")
    ):
        return dict(status="unknown", checks={n: _unknown("SCOPE_REQUIRED") for n in names})
    if (observation["snapshot"], observation["profile"]) != (snapshot, profile):
        return dict(status="stale", checks={n: _unknown("SCOPE_MISMATCH") for n in names})

    checks = {}
    modes = observation.get("modes")
    if not isinstance(modes, list) or not all(isinstance(m, dict) for m in modes):
        checks["modeExclusion"] = _unknown("MODES_UNDEFINED")
        checks["clockReset"] = _unknown("MODES_UNDEFINED")
    else:
        if not {"functional", "test"} <= {m.get("kind") for m in modes}:
            checks["modeExclusion"] = _unknown("MODE_KIND_MISSING")
        else:
            checks["modeExclusion"] = rules.check_mode_exclusion(modes)
        switch = observation.get("modeSwitch") or {}
        if not isinstance(switch, dict):
            switch = {}
        def resolve(key, kind):
            ref = switch.get(key)
            matches = [m for m in modes if ref and m.get("id") == ref and m.get("kind") == kind]
            return matches[0] if len(matches) == 1 else None
        functional = resolve("functionalRef", "functional")
        test = resolve("testRef", "test")
        checks["clockReset"] = (rules.check_clock_reset_switch(test, functional)
                                if test is not None and functional is not None
                                else _unknown("MODE_SWITCH_UNRESOLVED"))

    phases = observation.get("phaseExpectations")
    checks["scanPhases"] = (rules.check_scan_phases(phases) if isinstance(phases, dict)
                            else _unknown("PHASES_UNDEFINED"))
    targets, assignments = observation.get("targetMemories"), observation.get("assignments")
    checks["memoryAssignment"] = (
        rules.check_memory_assignment(targets, assignments)
        if isinstance(targets, list) and all(isinstance(t, str) or isinstance(t, dict) and "status" in t for t in targets)
        and isinstance(assignments, list) and all(isinstance(a, dict) for a in assignments)
        else _unknown("MEMORY_LIST_UNDEFINED"))
    expectations = observation.get("memoryExpectations")
    checks["memoryExpectations"] = (
        rules.check_memory_test_expectations(expectations, observation.get("repairPolicy"))
        if isinstance(expectations, dict) else _unknown("MEMORY_EXPECTATIONS_UNDEFINED"))
    coverage = observation.get("coverage")
    checks["coverage"] = (rules.keep_coverage_separate(coverage) if isinstance(coverage, list)
                          and all(isinstance(r, dict) for r in coverage)
                          else _unknown("COVERAGE_UNDEFINED"))
    if isinstance(coverage, list) and all(isinstance(r, dict) for r in coverage):
        if not coverage or any(r.get("value") is None or isinstance(r.get("value"), dict) for r in coverage):
            checks["coverage"]["status"] = "unknown"
            checks["coverage"]["unknowns"].append(dict(code="COVERAGE_VALUE_UNKNOWN"))
    status = ("violation" if any(c["status"] == "violation" for c in checks.values())
              else "unknown" if any(c["status"] == "unknown" for c in checks.values()) else "ok")
    return dict(status=status, checks=checks)
