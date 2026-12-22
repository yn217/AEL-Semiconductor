"""IP別独立Oracleの共通契約 (docs/ip-independent-oracle-contract.md, v0.34 候補)。

実装範囲: 共通実行契約(OracleInput/OracleResult)、同期FIFOの独立oracle、
変異体の集計規則、33シナリオ候補の扱い。他4 IPのoracleは未実装(TBD)。
"""
from collections import deque

STATUSES = ("pass", "fail", "unknown", "not_run")
SUPPORTED_FIXTURES = {"sync_fifo": "実装済み"}
PENDING_FIXTURES = ("async_fifo", "axi_write_arbiter", "l2_mshr", "noc")
REQUIRED_INPUT = ("fixtureId", "sourceDigest", "profileId", "initialState", "events", "assumptions", "oracleVersion")
REQUIRED_EVENT = ("domain", "edge", "phase", "inputs", "observedHandshake")
PHASES = ("pre", "sample", "post")
FIFO_DEPTH = 32
FIFO_WIDTH = 8
FIFO_PROFILE = "default"


def validate_input(oi):
    """欠落フィールドを列挙。空なら入力は構造的に有効。"""
    problems = [f"missing:{k}" for k in REQUIRED_INPUT if k not in oi]
    for i, ev in enumerate(oi.get("events") or []):
        problems += [f"event[{i}] missing:{k}" for k in REQUIRED_EVENT if k not in ev]
        if ev.get("phase") not in PHASES and "phase" in ev:
            problems.append(f"event[{i}] bad phase:{ev['phase']}")
    return problems


def result(case_id, checkpoint_id, refs, expected, actual, status, reason, event_ref, environment_violation=False):
    assert status in STATUSES
    return {"caseId": case_id, "checkpointId": checkpoint_id, "requirementRefs": list(refs),
            "expected": expected, "actual": actual, "status": status, "reason": reason,
            "eventRef": event_ref, "environmentViolation": environment_violation}


def _cmp(case_id, cp, refs, expected, actual, ref):
    if actual is None:
        return result(case_id, cp, refs, expected, None, "unknown", "unobserved", ref)
    ok = expected == actual
    return result(case_id, cp, refs, expected, actual, "pass" if ok else "fail",
                  "match" if ok else "mismatch", ref)


def run_sync_fifo(oi, case_id="C1"):
    """期待受付をpre状態から算出し、観測と比較後にledgerを更新する。DUTの誤受付は取り込まない。"""
    problems = validate_input(oi)
    if problems:
        return [result(case_id, "input", [], "valid OracleInput", problems, "unknown", "invalid_input", None)]
    if oi["fixtureId"] != "sync_fifo":
        return [result(case_id, "input", [], "sync_fifo", oi["fixtureId"], "unknown", "wrong_fixture", None)]
    if oi["profileId"] != FIFO_PROFILE:
        return [result(case_id, "profile", [], FIFO_PROFILE, oi["profileId"], "unknown",
                       "profile_not_specified(other configs are TBD)", None)]
    init = oi["initialState"]
    if init.get("mode") not in ("reset", "local"):
        return [result(case_id, "initialState", [], "reset|local", init.get("mode"), "unknown",
                       "initial_state_origin_unspecified", None)]
    q = deque(init.get("queue", []))
    local = init["mode"] == "local"  # 局所遷移試験。到達可能とは断定しない
    if len(q) > FIFO_DEPTH:
        return [result(case_id, "initialState", [], f"len<={FIFO_DEPTH}", len(q), "unknown", "illegal_initial_state", None, True)]
    accepted_wr = accepted_rd = 0
    out = []
    for i, ev in enumerate(oi["events"]):
        ref = f"event[{i}]"
        inp, obs = ev["inputs"], ev["observedHandshake"]
        if inp.get("rst"):
            q.clear()
            accepted_wr = accepted_rd = 0
            for sig in ("rd_valid", "rd_data", "wr_ptr", "rd_ptr"):
                out.append(_cmp(case_id, f"reset.{sig}", ["sync_fifo.reset"], 0, obs.get(sig), ref))
            continue
        pre_len = len(q)
        exp_wr = bool(inp.get("wr_en")) and pre_len < FIFO_DEPTH
        exp_rd = bool(inp.get("rd_en")) and pre_len > 0
        head = q[0] if q else None
        if exp_wr and not (0 <= inp.get("wr_data", -1) < (1 << FIFO_WIDTH)):
            out.append(result(case_id, "wr_data", ["sync_fifo.width"], f"0..{(1 << FIFO_WIDTH) - 1}",
                              inp.get("wr_data"), "unknown", "environment_violation", ref, True))
            continue
        out.append(_cmp(case_id, "wr_accept", ["sync_fifo.write"], exp_wr, obs.get("wr_accept"), ref))
        out.append(_cmp(case_id, "rd_accept", ["sync_fifo.read"], exp_rd, obs.get("rd_accept"), ref))
        if exp_rd:
            out.append(_cmp(case_id, "rd_data", ["sync_fifo.read"], head, obs.get("rd_data"), ref))
            q.popleft()
            accepted_rd += 1
        if exp_wr:
            q.append(inp["wr_data"])
            accepted_wr += 1
        if "wr_ptr" in obs or "rd_ptr" in obs:
            if local:
                out.append(result(case_id, "ptr", ["sync_fifo.ptr"], None, None, "unknown",
                                  "pointer base unknown in local-state test", ref))
            else:
                out.append(_cmp(case_id, "wr_ptr", ["sync_fifo.ptr"], accepted_wr % FIFO_DEPTH, obs.get("wr_ptr"), ref))
                out.append(_cmp(case_id, "rd_ptr", ["sync_fifo.ptr"], accepted_rd % FIFO_DEPTH, obs.get("rd_ptr"), ref))
    return out


def run_oracle(oi, case_id="C1"):
    """未実装IPは決して pass にせず not_run を返す。"""
    fid = oi.get("fixtureId")
    if fid == "sync_fifo":
        return run_sync_fifo(oi, case_id)
    reason = "oracle_not_implemented" if fid in PENDING_FIXTURES else "unknown_fixture"
    return [result(case_id, "oracle", [], None, None, "not_run", reason, None)]


def summarize(results):
    """全体statusは最悪値。一部PASSを全体へ流用しない。環境違反は別軸。"""
    counts = {s: 0 for s in STATUSES}
    for r in results:
        counts[r["status"]] += 1
    env = sum(1 for r in results if r.get("environmentViolation"))
    if not results or counts["not_run"] == len(results):
        overall = "not_run"
    elif counts["fail"]:
        overall = "fail"
    elif counts["unknown"] or counts["not_run"]:
        overall = "unknown"
    else:
        overall = "pass"
    return {"overall": overall, "counts": counts, "environmentViolations": env}


def classify_mutant(mutant, control_results):
    """mutant: {id,kind(rtl|spec),baseDigest,changedLocation,intendedCheckpoint,compiled,results}。"""
    for k in ("id", "kind", "baseDigest", "changedLocation", "intendedCheckpoint"):
        if not mutant.get(k):
            return {"id": mutant.get("id"), "verdict": "invalid", "reason": f"missing:{k}"}
    if any(r["status"] == "fail" for r in control_results):
        return {"id": mutant["id"], "verdict": "invalid", "reason": "control_failed"}
    if summarize(control_results)["overall"] != "pass":
        return {"id": mutant["id"], "verdict": "unknown", "reason": "control_not_passed"}
    if not mutant.get("compiled"):
        return {"id": mutant["id"], "verdict": "compile_error", "reason": "not_killed"}
    res = mutant.get("results") or []
    if not res or all(r["status"] == "not_run" for r in res):
        return {"id": mutant["id"], "verdict": "not_run", "reason": "no_results"}
    hit = [r for r in res if r["status"] == "fail" and r["checkpointId"] == mutant["intendedCheckpoint"]]
    if hit:
        return {"id": mutant["id"], "verdict": "killed", "reason": "intended_checkpoint_failed"}
    if any(r["status"] == "fail" for r in res):
        return {"id": mutant["id"], "verdict": "killed_other_checkpoint", "reason": "unintended_checkpoint"}
    if any(r["status"] == "unknown" for r in res):
        return {"id": mutant["id"], "verdict": "unknown", "reason": "unobserved"}
    return {"id": mutant["id"], "verdict": "survived", "reason": "no_fail"}


def aggregate_mutants(verdicts, kinds):
    """RTL故障検出と仕様漏れ検出を別集計。killedのみ検出数に入れる。"""
    out = {}
    for kind in ("rtl", "spec"):
        vs = [v for v, k in zip(verdicts, kinds) if k == kind]
        out[kind] = {"total": len(vs), "killed": sum(v["verdict"] == "killed" for v in vs),
                     "other": sum(v["verdict"] not in ("killed",) for v in vs)}
    return out


def scenario_candidate_status(scenario):
    """33シナリオは候補。独立人承認・実行の両証跡がなければ gold/実行済みと扱わない。"""
    approved = bool(scenario.get("independentApproval"))
    executed = bool(scenario.get("runManifestRef"))
    return {"id": scenario.get("id"), "gold": "approved" if approved else "candidate",
            "executed": executed, "acceptance": "pending_independent_review"}
