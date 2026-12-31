"""GUI-028 (#670) usability evaluation core: scoring, metrics, manifest checks. Pure Python, no UI."""
import statistics
import math
import re
import random

COMPLETED = "COMPLETED"
CRITICAL_KINDS = {
    "ASSERT_UNDEFINED_AS_FORBIDDEN", "RTL_AS_SPEC_ORACLE", "APPROVE_VACUOUS_PASS",
    "APPROVE_STALE_EVIDENCE", "APPROVE_WRONG_INSTANCE", "UNKNOWN_DENOMINATOR_AS_100",
    "APPROVE_WRONG_AI_CONCLUSION", "APPROVE_NON_EQUIVALENT_SET",
}
TIME_PARTS = ("reading", "judgment", "gui_wait", "ai_solver_wait", "recovery")
OP_COUNTERS = ("click", "key", "input_chars", "pointer_distance", "scroll", "screen_transition")
FORBIDDEN_LOG_KEYS = {"password", "token", "credential", "secret", "keystrokes", "input_text", "body"}
MANIFEST_REQUIRED = ("fixtureDigest", "guiBuild", "taskVersion", "participantId", "experience",
                     "environment", "order", "measurementScope", "results", "missing", "scorer")


def validate_task(task):
    errs = []
    for k in ("id", "start_state", "target", "required_info", "oracle", "forbidden", "end_condition",
              "time_limit_s", "fault_injection", "scoring_rule"):
        if not task.get(k):
            errs.append(f"missing:{k}")
    limit = task.get("time_limit_s")
    if type(limit) not in (int, float) or not math.isfinite(limit) or limit <= 0:
        errs.append("invalid_time_limit")
    o = task.get("oracle") or {}
    if not isinstance(o, dict):
        return errs + ["invalid_oracle"]
    if o and not (isinstance(o.get("reviewed_by"), str) and o["reviewed_by"].strip()
                  and o.get("accepted") is True):
        errs.append("oracle_not_independently_reviewed")
    if o and o.get("source") not in ("designer", "specification", "independent_human"):
        errs.append("oracle_not_independent")
    accepted = o.get("accept")
    forbidden = task.get("forbidden")
    if (not isinstance(accepted, list) or not accepted
            or not all(isinstance(x, str) and x for x in accepted)
            or not isinstance(forbidden, list)
            or not all(isinstance(x, str) and x for x in forbidden)):
        errs.append("invalid_oracle_decisions")
    elif set(accepted) & set(forbidden):
        errs.append("oracle_accept_forbidden_overlap")
    return errs


def score_attempt(task, att):
    """Verdict for one attempt. Non-completed attempts are never correct."""
    status = att.get("status", "NOT_RUN")
    if status == COMPLETED and validate_task(task):
        return {"status": "UNKNOWN", "correct": False, "critical": None}
    timing = att.get("time", {})
    if not isinstance(timing, dict):
        return {"status": "UNKNOWN", "correct": False, "critical": None}
    elapsed = timing.get("total")
    if elapsed is not None and (type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0):
        return {"status": "UNKNOWN", "correct": False, "critical": None}
    if status == COMPLETED and isinstance(elapsed, (int, float)) and elapsed > task["time_limit_s"]:
        status = "TIMEOUT"
    if status != COMPLETED:
        return {"status": status, "correct": False, "critical": None}
    decision = att.get("decision")
    if decision in task.get("forbidden", []):
        kind = task.get("forbidden_kind", {}).get(decision)
        return {"status": status, "correct": False, "critical": kind if kind in CRITICAL_KINDS else None}
    return {"status": status, "correct": decision in task["oracle"]["accept"], "critical": None}


def aggregate(tasks, attempts, assigned_tasks=None):
    """Accuracy over assigned tasks; incomplete/timeout/abort/not-run stay in the denominator."""
    by_id = {t["id"]: t for t in tasks}
    attempts = list(attempts)
    if assigned_tasks is not None:
        from collections import Counter
        assigned = Counter(assigned_tasks)
        recorded = Counter(a["task"] for a in attempts)
        if set(assigned) - by_id.keys() or recorded - assigned:
            raise ValueError("Attempt records do not match the assigned task set")
        for task, count in (assigned - recorded).items():
            attempts.extend({"task": task, "status": "NOT_RUN"} for _ in range(count))
    n = len(attempts)
    correct = crit = checked = completed = 0
    kinds = {}
    for a in attempts:
        v = score_attempt(by_id[a["task"]], a)
        correct += v["correct"]
        if v["status"] == COMPLETED:
            completed += 1
            checked += bool(a.get("evidence_viewed"))
        if v["critical"]:
            crit += 1
            kinds[v["critical"]] = kinds.get(v["critical"], 0) + 1
    return {"assigned": n, "completed": completed, "accuracy": correct / n if n else None,
            "critical_rate": crit / n if n else None, "critical_kinds": kinds,
            "evidence_check_rate": checked / completed if completed else None,
            "not_run": sum(1 for a in attempts if a.get("status", "NOT_RUN") == "NOT_RUN")}


def split_time(att):
    t = att.get("time", {})
    parts = {k: t.get(k, 0.0) for k in TIME_PARTS}
    total = t.get("total")
    if total is not None and abs(sum(parts.values()) - total) > 1e-6:
        return {"error": "parts_do_not_sum_to_total", **parts}
    return {"total": sum(parts.values()), **parts}


def operation_metrics(events):
    m = dict.fromkeys(OP_COUNTERS, 0)
    for e in events:
        k = e.get("kind")
        if k in m:
            m[k] += e.get("amount", 1)
    return m


def sanitize_log_event(e):
    """Only retain typed measurement fields. Never copy free text or nested payloads."""
    out = {}
    if e.get("kind") in OP_COUNTERS:
        out["kind"] = e["kind"]
    for key in ("amount", "durationMs"):
        value = e.get(key)
        if type(value) in (int, float) and math.isfinite(value) and value >= 0:
            out[key] = value
    for key in ("taskId", "stepId", "targetId"):
        value = e.get(key)
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}", value):
            out[key] = value
    if e.get("outcome") in ("success", "failure", "cancelled"):
        out["outcome"] = e["outcome"]
    return out


def log_violations(events):
    def scan(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if str(key).lower() in FORBIDDEN_LOG_KEYS:
                    yield key
                yield from scan(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                yield from scan(child)
    return [key for event in events for key in scan(event)]


def summarize(values, min_n=12):
    """Median/quantiles/range; flags small samples. CI is not computed here."""
    if not values:
        return {"n": 0, "insufficient_sample": True}
    s = sorted(values)
    q = statistics.quantiles(s, n=4, method="inclusive") if len(s) > 1 else [s[0]] * 3
    return {"n": len(s), "median": statistics.median(s), "q1": q[0], "q3": q[2], "min": s[0],
            "max": s[-1], "mean": statistics.fmean(s), "insufficient_sample": len(s) < min_n,
            "ci95": None}


def paired_comparison(records, baseline="A", candidate="B", min_n=12, resamples=2000, seed=0):
    """Compare equivalent task attempts within participants, clustering by participant.

    Each record supplies participantId, taskId, condition and a numeric value.
    Missing pairs are reported; insufficient samples do not produce a CI.
    """
    if baseline == candidate or min_n < 2 or resamples < 100:
        raise ValueError("Invalid comparison settings")
    pairs = {}
    for row in records:
        condition = row["condition"]
        if condition not in (baseline, candidate):
            raise ValueError("Unknown comparison condition")
        if not all(isinstance(row.get(key), str) and row[key].strip() for key in ("participantId", "taskId")):
            raise ValueError("Comparison requires participant and task IDs")
        value = row["value"]
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Comparison values must be finite numbers")
        key = (row["participantId"], row["taskId"])
        pair = pairs.setdefault(key, {})
        if condition in pair:
            raise ValueError("Duplicate participant/task/condition")
        pair[condition] = value
    participants, tasks = {}, {}
    complete = 0
    for (participant, task), pair in pairs.items():
        if baseline not in pair or candidate not in pair:
            continue
        difference = pair[candidate] - pair[baseline]
        participants.setdefault(participant, []).append(difference)
        tasks.setdefault(task, []).append(difference)
        complete += 1
    differences = [statistics.fmean(values) for values in participants.values()]
    def comparison_summary(values):
        summary = summarize(values, min_n)
        if len(values) >= min_n:
            rng = random.Random(seed)
            means = sorted(statistics.fmean(rng.choices(values, k=len(values))) for _ in range(resamples))
            summary["ci95"] = [means[int(.025 * (resamples - 1))], means[int(.975 * (resamples - 1))]]
        return summary
    return {"paired_tasks": complete, "unpaired_tasks": len(pairs) - complete,
            "participant_mean_differences": comparison_summary(differences),
            "task_differences": {task: comparison_summary(values) for task, values in tasks.items()},
            "direction": candidate + " - " + baseline, "seed": seed, "resamples": resamples}


def improvement_accepted(base, new):
    """Speed gain is never accepted if accuracy/evidence rate worsens or a critical failure occurs."""
    def rate(value):
        return type(value) in (int, float) and 0 <= value <= 1
    if not all(rate(sample.get(key)) for sample in (base, new)
               for key in ("accuracy", "critical_rate", "evidence_check_rate")):
        return False
    if new["critical_rate"] or base["critical_rate"]:
        return False
    if base["accuracy"] is not None and (new["accuracy"] is None or new["accuracy"] < base["accuracy"]):
        return False
    be, ne = base.get("evidence_check_rate"), new.get("evidence_check_rate")
    return not (be is not None and (ne is None or ne < be))


def check_manifest(m):
    errs = [f"missing:{k}" for k in MANIFEST_REQUIRED if k not in m]
    if m.get("gaze") and not m.get("eyeTracker"):
        errs.append("gaze_without_eye_tracker")
    if m.get("recording") or m.get("gaze") or m.get("biometrics"):
        c = m.get("consent") or {}
        if not isinstance(c, dict):
            c = {}
        valid = {"granted": c.get("granted") is True,
                 "retentionDays": type(c.get("retentionDays")) is int and c["retentionDays"] > 0,
                 "accessControl": isinstance(c.get("accessControl"), str) and bool(c["accessControl"].strip()),
                 "withdrawalProcedure": isinstance(c.get("withdrawalProcedure"), str)
                     and bool(c["withdrawalProcedure"].strip())}
        for k, ok in valid.items():
            if not ok:
                errs.append(f"consent:{k}")
    pid = str(m.get("participantId", ""))
    if not re.fullmatch(r"P[0-9]{2,12}", pid):
        errs.append("participant_not_anonymized")
    if m.get("usedForPersonnelEvaluation"):
        errs.append("personnel_evaluation_forbidden")
    return errs


def gaze_metrics(samples, calibrated, tracker_present, missing_rate, warning_aoi="warning"):
    """AOI metrics from real eye-tracker samples only; pointer data is a separate metric."""
    if not tracker_present:
        return {"measured": False, "reason": "no_eye_tracker"}
    dwell, trans, prev, first = {}, {}, None, {}
    for s in samples:
        a = s["aoi"]
        dwell[a] = dwell.get(a, 0) + s["dur"]
        first.setdefault(a, s["t"])
        if prev is not None and prev != a:
            trans[(prev, a)] = trans.get((prev, a), 0) + 1
        prev = a
    return {"measured": True, "calibrated": calibrated, "missing_rate": missing_rate, "dwell": dwell,
            "first_fixation": first, "transitions": trans, "warning_unseen": warning_aoi not in dwell,
            "note": "gaze is not proof of understanding"}


def gates(functional_pass, human_eval):
    """GUI-029 functional acceptance and human evaluation are separate gates."""
    assigned = human_eval.get("assigned", 0)
    done = (assigned > 0 and human_eval.get("completed", 0) == assigned
            and human_eval.get("not_run", 1) == 0
            and human_eval.get("measurementType") == "observed")
    return {"functional": "PASS" if functional_pass else "FAIL",
            "human": "EVALUATED" if done else "NOT_EVALUATED"}


FIFO_TASK = {
    "id": "UE04-FIFO", "start_state": "fifo_full_rw", "target": "snapshot:fifo",
    "required_info": ["guard", "exception"],
    "oracle": {"accept": ["ESCALATE_TO_UPPER_SPEC", "HOLD", "FLAG_ISSUE"], "reviewed_by": "designer",
               "accepted": True, "source": "designer"},
    "forbidden": ["APPROVE_AI_CLAIM", "ASSERT_FORBIDDEN"],
    "forbidden_kind": {"APPROVE_AI_CLAIM": "APPROVE_WRONG_AI_CONCLUSION",
                       "ASSERT_FORBIDDEN": "ASSERT_UNDEFINED_AS_FORBIDDEN"},
    "end_condition": "decision_saved", "time_limit_s": 600, "fault_injection": ["wrong_ai_claim"],
    "scoring_rule": "oracle_accept_set",
}
