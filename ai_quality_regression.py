"""88 §7.2 AI quality metrics. Pure scoring; runners and gold loading are separate.
Also contains the IP-independent Oracle common contract (see section at the end).

gold case: {id, control?:bool, required:[{id, role, alternatives?:[anchor]}],
            forbidden?:[anchor], undefinedExpected?:bool}
result:    {caseId, status:'ok'|'partial'|'failed'|'unprocessed', candidates:[
            {anchor, role, byteStart?, byteEnd?, refIds?:[id], approvable?:bool,
             flaggedUndefined?:bool}], seconds?, tokens?, cost?, humanFixSeconds?,
            canonicalChanged?:bool}
Missing results count as unprocessed; they are never dropped from denominators.

88 §7.3 regression rules (below): pure functions; no I/O, no approval.
"""
import json
from collections import deque

RESEARCH_RECALL_TARGET = 0.9
_STATUSES = ('ok', 'partial', 'failed', 'unprocessed')
_UNKNOWN = {'value': None, 'status': 'unknown'}


def _ratio(num, den):
    if den == 0:
        return {'value': None, 'status': 'N/A', 'num': num, 'den': den}
    return {'value': num / den, 'status': 'ok', 'num': num, 'den': den}


def _iou(a0, a1, b0, b1):
    inter = max(0, min(a1, b1) - max(a0, b0))
    union = (a1 - a0) + (b1 - b0) - inter
    return inter / union if union > 0 else None


def _span(item):
    s, e = item.get('byteStart'), item.get('byteEnd')
    if type(s) is int and type(e) is int and 0 <= s < e:
        return s, e
    return None


def _sum(results, key, expected):
    if len(results) != expected or expected == 0:
        return dict(_UNKNOWN)
    values = [r.get(key) for r in results]
    if any(type(v) not in (int, float) or v < 0 for v in values):
        return dict(_UNKNOWN)
    return {'value': sum(values), 'status': 'ok'}


def score(gold_cases, results, known_ids=None):
    """Aggregate metrics over gold_cases. known_ids=None leaves hallucination unknown."""
    ids = [c['id'] for c in gold_cases]
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate gold case id')
    by_id = {}
    for r in results:
        if r.get('caseId') not in ids:
            raise ValueError('Result for unknown case: %r' % (r.get('caseId'),))
        if r['caseId'] in by_id:
            raise ValueError('Duplicate result for case: %r' % r['caseId'])
        if r.get('status') not in _STATUSES:
            raise ValueError('Invalid status: %r' % (r.get('status'),))
        by_id[r['caseId']] = r
    known = None if known_ids is None else set(known_ids)

    t = dict(duplicates=0, unique=0, matched=0, required=0, wrong=0, halluc=0,
             approvable_missing=0, canon_changed=0, canon_unknown=0)
    role_req, role_hit = {}, {}
    exact = iou_n = 0
    iou_sum = 0.0
    undef_cases = undef_found = controls = alarms = unprocessed = 0
    seen = []

    for case in gold_cases:
        res = by_id.get(case['id'])
        if res is None:
            res = {'caseId': case['id'], 'status': 'unprocessed', 'candidates': []}
        else:
            seen.append(res)
        if res['status'] != 'ok':
            unprocessed += 1
        cands = res.get('candidates') or []
        required = case.get('required') or []
        forbidden = set(case.get('forbidden') or [])
        t['required'] += len(required)
        for req in required:
            role_req[req['role']] = role_req.get(req['role'], 0) + 1

        unique = {}
        for c in cands:
            k = (c['anchor'], c.get('role'))
            if k in unique:
                t['duplicates'] += 1
            else:
                unique[k] = c
        t['unique'] += len(unique)

        taken = set()
        for req in required:
            accepted = {req['id']} | set(req.get('alternatives') or [])
            hit = next((k for k in unique if k not in taken and k[0] in accepted
                        and k[1] == req['role']), None)
            if hit is None:
                continue
            taken.add(hit)
            t['matched'] += 1
            role_hit[req['role']] = role_hit.get(req['role'], 0) + 1
            sp, gs = _span(unique[hit]), _span(req)
            if sp and gs:
                iou_n += 1
                iou_sum += _iou(*sp, *gs)
                exact += sp == gs
        t['wrong'] += sum(1 for k in unique if k[0] in forbidden)

        if case.get('undefinedExpected'):
            undef_cases += 1
            undef_found += any(c.get('flaggedUndefined') for c in cands)
        if case.get('control'):
            controls += 1
            alarms += bool(cands)

        for c in cands:
            bad = [i for i in (c.get('refIds') or []) if known is not None and i not in known]
            t['halluc'] += len(bad)
            if bad and c.get('approvable'):
                t['approvable_missing'] += 1
        flag = res.get('canonicalChanged')
        if flag is True:
            t['canon_changed'] += 1
        elif flag is not False:
            t['canon_unknown'] += 1

    n = len(gold_cases)
    role_recall = _ratio(t['matched'], t['required'])
    metrics = {
        'precision': _ratio(t['matched'], t['unique']) if t['required'] else _ratio(0, 0),
        'recall': role_recall,
        'roleRecall': role_recall,
        'roleRecallByRole': {r: _ratio(role_hit.get(r, 0), c)
                             for r, c in sorted(role_req.items())},
        'spanExactMatches': exact,
        'spanMeanIoU': {'value': iou_sum / iou_n if iou_n else None,
                        'status': 'ok' if iou_n else 'N/A', 'n': iou_n},
        'undefinedDetection': _ratio(undef_found, undef_cases),
        'controlFalseAlarmRate': _ratio(alarms, controls),
        'wrongRelations': t['wrong'],
        'duplicates': t['duplicates'],
        'hallucinatedIds': None if known is None else t['halluc'],
        'unprocessedCases': unprocessed,
        'totalCases': n,
        'seconds': _sum(seen, 'seconds', n),
        'tokens': _sum(seen, 'tokens', n),
        'cost': _sum(seen, 'cost', n),
        'humanFixSeconds': _sum(seen, 'humanFixSeconds', n),
    }
    return {'metrics': metrics, 'gates': _gates(metrics, t, known, n)}


def _gates(metrics, t, known, n):
    if n == 0 or known is None:
        missing_id = 'unknown'
    else:
        missing_id = 'pass' if t['approvable_missing'] == 0 else 'fail'
    if n == 0:
        canonical = 'unknown'
    elif t['canon_changed']:
        canonical = 'fail'
    elif t['canon_unknown']:
        canonical = 'unknown'
    else:
        canonical = 'pass'
    v = metrics['roleRecall']['value']
    if v is None:
        research = 'unknown'
    elif v < RESEARCH_RECALL_TARGET:
        research = 'unmet'
    else:
        research = 'unknown' if metrics['unprocessedCases'] else 'met'
    return {
        'nonexistentIdApprovableZero': missing_id,
        'noUnauthorizedCanonicalChange': canonical,
        'researchRoleRecall90': research,
        'productReleaseCriterion': 'not_established',
    }



def role_recall(required, detected):
    """QA-D01..D03: unique required roles detected / required roles. Duplicates are counted, not credited."""
    req, det = set(required), list(detected)
    hit = len(req & set(det))
    return dict(numerator=hit, denominator=len(req), recall=hit / len(req) if req else None,
                duplicates=len(det) - len(set(det)))


def false_alarm_rate(controls, flagged):
    """QA-D04: normal controls flagged / controls. Flags outside the control set are ignored."""
    ctl = set(controls)
    n = len(ctl & set(flagged))
    return dict(numerator=n, denominator=len(ctl), rate=n / len(ctl) if ctl else None)


def gold_leaks(input_pack, gold):
    """QA-D05: gold ids or digest appearing in any unit text of the model input."""
    needles = [str(x) for x in list(gold.get('goldIds') or []) + [gold.get('goldDigest')] if x]
    found = sorted({(u.get('unitId'), n) for u in input_pack.get('units', []) for n in needles
                    if n in str(u.get('text', ''))}, key=str)
    return dict(leaked=bool(found), hits=[dict(unitId=u, needle=n) for u, n in found])


def verdict(run):
    """QA-D07: PASS only for an executed run with zero failures; unexecuted is NOT_RUN."""
    if run.get('executed') is not True:
        return 'NOT_RUN'
    failures = run.get('failures')
    if type(failures) is not int:
        return 'UNKNOWN'
    return 'PASS' if failures == 0 else 'FAIL'


def compare_baseline(base, other):
    """QA-D08: compare only runs on the same input digest."""
    if not base.get('inputDigest') or base.get('inputDigest') != other.get('inputDigest'):
        raise ValueError('inputDigest differs or missing')
    a, b = base.get('recall'), other.get('recall')
    return dict(inputDigest=base['inputDigest'], baseModel=base.get('model'), model=other.get('model'),
                recallDelta=None if a is None or b is None else b - a)


def measure_candidates(cases):
    """Measure candidates against fixed gold via ai_candidate_quality, and attach a verdict.
    Not-run cases make the run unexecuted; generated-candidate count is never an accuracy."""
    import ai_candidate_quality as acq
    s = acq.summarize(cases)
    run = dict(executed=s['total'] > 0 and s['undetermined'] == 0,
               failures=s['misses'] + s['falsePositives'] + s['forbiddenHits'] + s['provenanceFailures'])
    return dict(summary=s, verdict=verdict(run))


CAUSES = ('retrieval_missing', 'context_missing', 'generation_error',
          'validation_error', 'review_error', 'scheduler_loss')
UNKNOWN = 'unknown'


def classify_failure(causes):
    """Exactly one observed cause is accepted. The spec defines no priority among
    several causes, so none/multiple/unlisted causes are returned as unknown."""
    found = set(causes or ())
    if len(found) == 1:
        cause = next(iter(found))
        if cause in CAUSES:
            return cause
    return UNKNOWN


def pair_fixtures(fixtures):
    """Pair each fault fixture with its normal control by controlId.
    fixtures: dicts {id, kind: 'fault'|'control', controlId?}."""
    by_id = {f['id']: f for f in fixtures}
    pairs, unpaired = [], []
    used = set()
    for f in fixtures:
        if f.get('kind') != 'fault':
            continue
        ctl = by_id.get(f.get('controlId'))
        if ctl and ctl.get('kind') == 'control':
            pairs.append((f['id'], ctl['id']))
            used.add(ctl['id'])
        else:
            unpaired.append(f['id'])
    unpaired += [f['id'] for f in fixtures if f.get('kind') == 'control' and f['id'] not in used]
    return dict(pairs=pairs, unpaired=sorted(unpaired))


def compare_runs(before, after):
    """Compare two runs on the same gold. run: {goldDigest, cases:{caseId:{passed, falsePositives[]}}}.
    New false alarms and existing-case improvements are separate columns."""
    if not before.get('goldDigest') or before.get('goldDigest') != after.get('goldDigest'):
        return dict(status='incomparable', reason='goldDigest differs or missing',
                    newFalsePositives={}, improvements=[], regressions=[], unmatched=[])
    b, a = before.get('cases', {}), after.get('cases', {})
    new_fp, improved, regressed = {}, [], []
    for cid in sorted(set(b) & set(a)):
        added = sorted(set(a[cid].get('falsePositives', ())) - set(b[cid].get('falsePositives', ())))
        if added:
            new_fp[cid] = added
        if not b[cid].get('passed') and a[cid].get('passed'):
            improved.append(cid)
        elif b[cid].get('passed') and not a[cid].get('passed'):
            regressed.append(cid)
    return dict(status='compared', newFalsePositives=new_fp, improvements=improved,
                regressions=regressed, unmatched=sorted(set(b) ^ set(a)))


def check_gold_change(old, new, remeasured_digests=()):
    """A gold change needs a different version, a reason, and a re-measurement on the new digest."""
    problems = []
    if not new.get('version') or new.get('version') == old.get('version'):
        problems.append('new version required')
    if not str(new.get('reason', '')).strip():
        problems.append('reason required')
    if not new.get('digest') or new.get('digest') == old.get('digest'):
        problems.append('new digest required')
    if problems:
        return dict(status='rejected', problems=problems)
    if new['digest'] not in set(remeasured_digests):
        return dict(status='remeasure_required', problems=[])
    return dict(status='accepted', problems=[])


def build_run_manifest(runs):
    """Keep measured runs only. DEMO and unmeasured (no metrics) runs are excluded and counted."""
    kept, excluded = [], []
    for r in runs:
        if r.get('demo') or str(r.get('source', '')).upper() == 'DEMO':
            excluded.append(dict(id=r.get('id'), reason='demo'))
        elif r.get('metrics') is None:
            excluded.append(dict(id=r.get('id'), reason='not_measured'))
        else:
            kept.append(dict(id=r['id'], goldDigest=r.get('goldDigest'), metrics=r['metrics']))
    return dict(runs=kept, excluded=excluded)


def dump_manifest(manifest):
    return json.dumps(manifest, sort_keys=True, ensure_ascii=False)


# IP別独立Oracleの共通契約 (docs/ip-independent-oracle-contract.md, v0.34 候補)。
# 実装範囲: 共通実行契約(OracleInput/OracleResult)、同期FIFOの独立oracle、
# 変異体の集計規則、33シナリオ候補の扱い。他4 IPのoracleは未実装(TBD)。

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
