"""88 §7.2 AI quality metrics. Pure scoring; runners and gold loading are separate.
Also contains the IP-independent Oracle common contract (see section at the end).

gold case: {id, control?:bool, required:[{id, role, alternatives?:[anchor]}],
            forbidden?:[anchor], undefinedExpected?:bool}
result:    {caseId, status:'ok'|'partial'|'failed'|'unprocessed', candidates:[
            {anchor, role, byteStart?, byteEnd?, refIds?:[id], approvable?:bool,
             flaggedUndefined?:bool}], seconds?, tokens?, cost?, humanFixSeconds?,
            canonicalChanged?:bool}
Missing results count as unprocessed; they are never dropped from denominators.

88 §7.3 regression rules (below): pure functions, except save_manifest/load_manifest; no approval.
"""

from sael.project.resources import RESOURCE_ROOT
import json
import math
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
    if any(type(v) not in (int, float) or v < 0 or not math.isfinite(v) for v in values):
        return dict(_UNKNOWN)
    return {'value': sum(values), 'status': 'ok'}


def _match_required(required, candidates):
    """Maximum one-to-one matching, including overlapping alternative anchor sets."""
    edges = []
    for req in required:
        accepted = dict.fromkeys([req['id'], *(req.get('alternatives') or [])])
        keys = ((anchor, req['role']) for anchor in accepted)
        edges.append([key for key in keys if key in candidates])
    owners, matches = {}, {}
    for start in range(len(required)):
        queue, visited, previous = deque([start]), {start}, {}
        free = None
        while queue and free is None:
            index = queue.popleft()
            for key in edges[index]:
                if key in previous:
                    continue
                previous[key] = index
                if key not in owners:
                    free = key
                    break
                owner = owners[key]
                if owner not in visited:
                    visited.add(owner)
                    queue.append(owner)
        while free is not None:
            index = previous[free]
            old = matches.get(index)
            owners[free], matches[index] = index, free
            free = old
    return matches


def score(gold_cases, results, known_ids=None):
    """Aggregate metrics over gold_cases. known_ids=None leaves hallucination unknown."""
    ids = [c['id'] for c in gold_cases]
    id_set = set(ids)
    if len(id_set) != len(ids):
        raise ValueError('Duplicate gold case id')
    by_id = {}
    for r in results:
        if r.get('caseId') not in id_set:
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
        # Failed or unprocessed attempts cannot contribute successful detections.
        cands = (res.get('candidates') or []) if res['status'] in ('ok', 'partial') else []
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

        matches = _match_required(required, unique)
        for index, req in enumerate(required):
            hit = matches.get(index)
            if hit is None:
                continue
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
        'falsePositives': t['unique'] - t['matched'],
        'missedRequired': t['required'] - t['matched'],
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
        missing_id = 'fail' if t['approvable_missing'] else 'unknown' if metrics['unprocessedCases'] else 'pass'
    if n == 0:
        canonical = 'unknown'
    elif t['canon_changed']:
        canonical = 'fail'
    elif t['canon_unknown'] or metrics['unprocessedCases']:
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
    if type(failures) is not int or failures < 0:
        return 'UNKNOWN'
    return 'PASS' if failures == 0 else 'FAIL'


def compare_baseline(base, other):
    """QA-D08: compare only runs on the same input digest."""
    if not base.get('inputDigest') or base.get('inputDigest') != other.get('inputDigest'):
        raise ValueError('inputDigest differs or missing')
    for field in ('goldDigest', 'snapshotId', 'profileId'):
        if (field in base or field in other) and (not base.get(field) or base.get(field) != other.get(field)):
            raise ValueError(field + ' differs or missing')
    a, b = base.get('recall'), other.get('recall')
    numeric = type(a) in (int, float) and type(b) in (int, float)
    comparison = dict(inputDigest=base['inputDigest'], baseModel=base.get('model'), model=other.get('model'),
                      recallDelta=b - a if numeric else None)
    # A missing measurement cannot be interpreted as an empty set of alarms.
    if 'falseAlarmIds' in base or 'falseAlarmIds' in other:
        def alarm_ids(run):
            values = run.get('falseAlarmIds')
            if not isinstance(values, (list, tuple, set, frozenset)) or any(
                    not isinstance(value, str) or not value for value in values):
                raise ValueError('falseAlarmIds must be measured case IDs in both runs')
            return set(values)
        old, new = alarm_ids(base), alarm_ids(other)
        comparison.update(newFalseAlarmIds=sorted(new - old), improvedFalseAlarmIds=sorted(old - new))
    return comparison


def summarize_trials(runs, expected_count):
    """Summarize repeated measurements of one pinned experiment without hiding missing trials."""
    if type(expected_count) is not int or expected_count < 1 or len(runs) > expected_count:
        raise ValueError('invalid expected trial count')
    identity_fields = ('inputDigest', 'goldDigest', 'snapshotId', 'profileId', 'modelVersion',
                       'templateDigest', 'retrievalDigest', 'policyDigest')
    identity = None
    seen = set()
    values = {}
    measured = 0
    for run in runs:
        pin = tuple(run.get(key) for key in identity_fields)
        if not all(isinstance(value, str) and value for value in pin):
            raise ValueError('incomplete experiment identity')
        if identity is not None and pin != identity:
            raise ValueError('experiment identity differs')
        identity = pin
        trial = run.get('trialId')
        if not isinstance(trial, str) or not trial or trial in seen:
            raise ValueError('missing or duplicate trialId')
        seen.add(trial)
        metrics = run.get('metrics')
        if run.get('executed') is not True or not isinstance(metrics, dict):
            continue
        measured += 1
        for key, value in metrics.items():
            if type(value) in (int, float) and math.isfinite(value):
                values.setdefault(key, []).append(value)
    distributions = {}
    for key, samples in sorted(values.items()):
        samples.sort()
        n = len(samples)
        median = (samples[(n - 1) // 2] + samples[n // 2]) / 2
        distributions[key] = dict(count=n, minimum=samples[0], median=median, maximum=samples[-1])
    return dict(expected=expected_count, measured=measured, unmeasured=expected_count - measured,
                distributions=distributions)


def measure_candidates(cases):
    """Measure candidates against fixed gold via ai_candidate_quality, and attach a verdict.
    Not-run cases make the run unexecuted; generated-candidate count is never an accuracy."""
    import ai_candidate_quality as acq
    s = acq.summarize(cases)
    run = dict(executed=s['total'] > 0 and s['undetermined'] == 0 and s['unprocessedObligations'] == 0,
               failures=s['misses'] + s['falsePositives'] + s['forbiddenHits'] + s['provenanceFailures'])
    return dict(summary=s, verdict=verdict(run))


def gold_set_to_measure_cases(gold_set):
    """GoldSet (contracts/schemas) to the key-based cases scored by measure_candidates. Alternatives are not supported."""
    cases = []
    for c in gold_set['cases']:
        if c.get('alternatives'):
            raise ValueError('alternatives are not supported by the key-based scorer: %s' % c['id'])
        cases.append(dict(id=c['id'], required=[a['anchorRef'] for a in c['requiredAnchors']],
                          forbidden=list(c['forbiddenCandidates']), control=bool(c['normalControl'])))
    return cases


def disagreement_summary(gold_set):
    """Judgment differences between reviewers per gold case. Recorded for review, not an accuracy input."""
    by_case = {c['id']: len(c['disagreements']) for c in gold_set['cases']}
    reviewers = sorted({d['reviewerRef'] for c in gold_set['cases'] for d in c['disagreements']})
    return dict(total=sum(by_case.values()), byCase=by_case,
                casesWithDisagreement=sorted(k for k, n in by_case.items() if n), reviewers=reviewers)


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
    if len(by_id) != len(fixtures):
        raise ValueError('duplicate fixture id')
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
    for key in ('profileId', 'goldVersion', 'snapshotId', 'inputDigest'):
        if (key in before or key in after) and (
                not before.get(key) or before.get(key) != after.get(key)):
            return dict(status='incomparable', reason='%s differs or missing' % key,
                        newFalsePositives={}, improvements=[], regressions=[], unmatched=[])
    b, a = before.get('cases', {}), after.get('cases', {})
    new_fp, improved, regressed, undecided, unmeasured_fp = {}, [], [], [], []
    for cid in sorted(set(b) & set(a)):
        alarms = [r[cid].get('falsePositives') for r in (b, a)]
        if any(not isinstance(values, (list, tuple, set, frozenset))
               or any(not isinstance(v, str) or not v for v in values) for values in alarms):
            unmeasured_fp.append(cid)
        else:
            added = sorted(set(alarms[1]) - set(alarms[0]))
            if added:
                new_fp[cid] = added
        if type(b[cid].get('passed')) is not bool or type(a[cid].get('passed')) is not bool:
            undecided.append(cid)
            continue
        if not b[cid].get('passed') and a[cid].get('passed'):
            improved.append(cid)
        elif b[cid].get('passed') and not a[cid].get('passed'):
            regressed.append(cid)
    unmatched = sorted(set(b) ^ set(a))
    return dict(status='partial' if unmatched or undecided or unmeasured_fp else 'compared',
                newFalsePositives=new_fp, improvements=improved, regressions=regressed,
                unmatched=unmatched, undecided=undecided, unmeasuredFalsePositives=unmeasured_fp)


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
            entry = dict(id=r['id'], goldDigest=r.get('goldDigest'), metrics=r['metrics'])
            for key in ('profileId', 'goldVersion'):
                if key in r:
                    entry[key] = r[key]
            kept.append(entry)
    return dict(runs=kept, excluded=excluded)


def dump_manifest(manifest):
    return json.dumps(manifest, sort_keys=True, ensure_ascii=False)


def save_manifest(path, runs):
    """Build the manifest (DEMO/unmeasured excluded) and write it to path as UTF-8 JSON.
    Refuses to write when no measured run remains, so an empty manifest is never saved."""
    manifest = build_run_manifest(runs)
    if not manifest['runs']:
        raise ValueError('No measured runs to save')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(dump_manifest(manifest))
    return manifest


def load_manifest(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


MANIFEST_FIELDS = ('id', 'targetVersion', 'inputDigest', 'modelVersion', 'promptVersion',
                   'reproCommand', 'unsupportedScope', 'artifactKind')
ARTIFACT_KINDS = ('design_proposal', 'reference_implementation', 'product', 'independent_acceptance')


def is_synthetic(evidence_class):
    return str(evidence_class or '').startswith('synthetic') or evidence_class == 'demo'


def build_measurement_manifest(runs):
    """Keep measured runs whose provenance is complete. DEMO, synthetic, unmeasured and incomplete runs are excluded and counted."""
    kept, excluded = [], []
    for r in runs:
        if r.get('demo') or str(r.get('source', '')).upper() == 'DEMO':
            excluded.append(dict(id=r.get('id'), reason='demo'))
        elif is_synthetic(r.get('evidenceClass')):
            excluded.append(dict(id=r.get('id'), reason='synthetic'))
        elif r.get('metrics') is None:
            excluded.append(dict(id=r.get('id'), reason='not_measured'))
        else:
            missing = [k for k in MANIFEST_FIELDS if not r.get(k) or r.get(k) == 'not_recorded']
            if 'artifactKind' not in missing and r['artifactKind'] not in ARTIFACT_KINDS:
                missing.append('artifactKind')
            if missing:
                excluded.append(dict(id=r.get('id'), reason='incomplete_record', missing=missing))
            else:
                kept.append({**{k: r[k] for k in MANIFEST_FIELDS},
                             'goldDigest': r.get('goldDigest'), 'metrics': r['metrics']})
    return dict(runs=kept, excluded=excluded)


def save_measurement_manifest(path, runs):
    """Write the measurement manifest as UTF-8 JSON. Refuses when no complete measured run remains."""
    manifest = build_measurement_manifest(runs)
    if not manifest['runs']:
        raise ValueError('No complete measured runs to save')
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(dump_manifest(manifest))
    return manifest


# IP別独立Oracleの共通契約 (docs/ip-independent-oracle-contract.md, v0.34 候補)。
# 実装範囲: 共通実行契約(OracleInput/OracleResult)、同期FIFOの独立oracle、
# 変異体の集計規則、33シナリオ候補の扱い。他4 IPのoracleは未実装(TBD)。

STATUSES = ("pass", "fail", "unknown", "not_run")
SUPPORTED_FIXTURES = {"sync_fifo": "実装済み", "async_fifo": "実装済み", "axi_write_arbiter": "実装済み",
                      "l2_mshr": "実装済み", "noc": "実装済み"}
PENDING_FIXTURES = ()
ORACLE_VERSION = "v0.34"
REQUIRED_INPUT = ("fixtureId", "sourceDigest", "profileId", "initialState", "events", "assumptions", "oracleVersion")
REQUIRED_EVENT = ("domain", "edge", "phase", "inputs", "observedHandshake")
PHASES = ("pre", "sample", "post")
FIFO_DEPTH = 32
FIFO_WIDTH = 8
FIFO_PROFILE = "default"


def validate_input(oi):
    """欠落フィールドを列挙。空なら入力は構造的に有効。"""
    if not isinstance(oi, dict):
        return ["input:not_object"]
    problems = [f"missing:{k}" for k in REQUIRED_INPUT if k not in oi]
    for key in ("fixtureId", "sourceDigest", "profileId", "oracleVersion"):
        if key in oi and (not isinstance(oi[key], str) or not oi[key]):
            problems.append(f"invalid:{key}")
    if "initialState" in oi and not isinstance(oi["initialState"], dict):
        problems.append("invalid:initialState")
    elif isinstance(oi.get("initialState"), dict) and "queue" in oi["initialState"]:
        if not isinstance(oi["initialState"]["queue"], list):
            problems.append("invalid:initialState.queue")
    if "assumptions" in oi and (not isinstance(oi["assumptions"], list) or
                                any(not isinstance(a, str) for a in oi["assumptions"])):
        problems.append("invalid:assumptions")
    events = oi.get("events", [])
    if not isinstance(events, list):
        problems.append("invalid:events")
        return problems
    for i, ev in enumerate(events):
        if not isinstance(ev, dict):
            problems.append(f"event[{i}] not_object")
            continue
        problems += [f"event[{i}] missing:{k}" for k in REQUIRED_EVENT if k not in ev]
        if ev.get("phase") not in PHASES and "phase" in ev:
            problems.append(f"event[{i}] bad phase:{ev['phase']}")
        for key in ("inputs", "observedHandshake"):
            if key in ev and not isinstance(ev[key], dict):
                problems.append(f"event[{i}] invalid:{key}")
        if "domain" in ev and (not isinstance(ev["domain"], str) or not ev["domain"]):
            problems.append(f"event[{i}] invalid:domain")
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


def _fifo_initial_violation(init, depth, width, case_id):
    queue = init.get("queue", [])
    if len(queue) > depth or (init.get("mode") == "reset" and queue) or any(
            type(value) is not int or not 0 <= value < (1 << width) for value in queue):
        return [result(case_id, "initialState", [], "legal queue; empty after reset", queue,
                       "unknown", "illegal_initial_state", None, True)]
    return None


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
    if oi["oracleVersion"] != ORACLE_VERSION:
        return [result(case_id, "oracleVersion", [], ORACLE_VERSION, oi["oracleVersion"], "unknown",
                       "oracle_version_mismatch", None)]
    init = oi["initialState"]
    if init.get("mode") not in ("reset", "local"):
        return [result(case_id, "initialState", [], "reset|local", init.get("mode"), "unknown",
                       "initial_state_origin_unspecified", None)]
    invalid = _fifo_initial_violation(init, FIFO_DEPTH, FIFO_WIDTH, case_id)
    if invalid:
        return invalid
    q = deque(init.get("queue", []))
    local = init["mode"] == "local"  # 局所遷移試験。到達可能とは断定しない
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
        if exp_wr and not (type(inp.get("wr_data")) is int and 0 <= inp["wr_data"] < (1 << FIFO_WIDTH)):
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
    return out + _tbd_results(case_id, oi, TBD_SYNC_FIFO)


# 契約で TBD/別要求とされた項目。assumptions で要求された場合は確定値にせず unknown を返す。
TBD_SYNC_FIFO = {"memory_non_update": "非受理writeのmemory非更新は内部観測/構造証跡が別要求",
                 "x_z": "X/Z の扱いはTBD", "other_config": "他構成はTBD"}
TBD_ASYNC_FIFO = {"flag_release_cycle": "flag解除の厳密cycleはTBD", "stopped_clock_deadline": "停止clockの解除期限は創作しない",
                  "cdc_physical": "物理skew/RDC/metastabilityはsimulationで合格にしない", "other_config": "他構成はTBD"}
TBD_AXI = {"violation_recovery": "LEN/LAST/BID違反の回復はTBD", "full_axi_compliance": "全AXI準拠は主張しない",
           "fairness_bound": "公平性は有限完了仮定付きで上限未定"}
TBD_MSHR = {"fairness_bound": "公平性上限は未定", "reset_response_discard": "reset前応答の廃棄は環境契約と分離",
            "violation_recovery": "環境違反の回復は未定義"}
TBD_NOC = {"violation_recovery": "違反回復はTBD(飽和で隠さない)", "network_deadlock_freedom": "ネットワーク全体は対象外",
           "progress_bound": "固定cycle上限は規定しない"}


def _tbd_results(case_id, oi, table):
    return [result(case_id, f"tbd.{a}", [], None, None, "unknown", f"TBD:{table[a]}", None)
            for a in oi.get("assumptions") or [] if a in table]


def _precheck(oi, fid, case_id):
    """共通の入力/fixture/profile/版/初期状態の検査。問題があれば unknown の結果列を返す。"""
    problems = validate_input(oi)
    if problems:
        return [result(case_id, "input", [], "valid OracleInput", problems, "unknown", "invalid_input", None)]
    if oi["fixtureId"] != fid:
        return [result(case_id, "input", [], fid, oi["fixtureId"], "unknown", "wrong_fixture", None)]
    if oi["profileId"] != FIFO_PROFILE:
        return [result(case_id, "profile", [], FIFO_PROFILE, oi["profileId"], "unknown",
                       "profile_not_specified(other configs are TBD)", None)]
    if oi["oracleVersion"] != ORACLE_VERSION:
        return [result(case_id, "oracleVersion", [], ORACLE_VERSION, oi["oracleVersion"], "unknown",
                       "oracle_version_mismatch", None)]
    mode = oi["initialState"].get("mode")
    if mode not in ("reset", "local"):
        return [result(case_id, "initialState", [], "reset|local", mode, "unknown",
                       "initial_state_origin_unspecified", None)]
    return None


def _idx(obs, key, k):
    v = obs.get(key)
    return v[k] if isinstance(v, (list, tuple)) and k < len(v) else None


def _cmp_list(case_id, cp, refs, expected, obs_list, ref):
    return [_cmp(case_id, f"{cp}[{k}]", refs, e, _idx({"v": obs_list}, "v", k), ref) for k, e in enumerate(expected)]


def _violation(case_id, cp, refs, detail, ref):
    """環境違反。回復は未定義なので以降は判定せず unknown で止める。"""
    return result(case_id, cp, refs, "legal environment", detail, "unknown",
                  "environment_violation; recovery TBD, evaluation stopped", ref, True)


def _edge_groups(events):
    """同一edge値のeventを1組にする(異domain同時edgeは共通pre)。組内phaseはpre<sample<postでなければ None。"""
    groups = []
    for ev in events:
        if groups and groups[-1][0] == ev["edge"]:
            groups[-1][1].append(ev)
        else:
            groups.append((ev["edge"], [ev]))
    for _, evs in groups:
        order = [PHASES.index(e["phase"]) for e in evs]
        if order != sorted(order):
            return None
    return groups


def _gray(b):
    return b ^ (b >> 1)


AFIFO_DEPTH = 32
AFIFO_WIDTH = 8
AFIFO_WRAP = 2 * AFIFO_DEPTH
AFIFO_SYNC_STAGES = 2


def _afifo_local_accept(case_id, cp, req, true_blocked, ready, obs_acc, flag, ref, refs):
    """局所受付。真の満杯/空では受理不可、余裕があるのにflag保守抑制は許容(解除cycleは創作しない)。"""
    if not req or true_blocked:
        return _cmp(case_id, cp, refs, False, obs_acc, ref)
    if obs_acc is None:
        return result(case_id, cp, refs, "accept|conservative_suppress", None, "unknown", "unobserved", ref)
    if obs_acc:
        return result(case_id, cp, refs, True, True, "pass", "match", ref)
    if ready is False:
        return result(case_id, cp, refs, "not_ready", False, "pass", "not_ready", ref)
    if flag is True:
        return result(case_id, cp, refs, "conservative_suppress", False, "pass", "conservative_suppression_allowed", ref)
    if flag is False:
        return result(case_id, cp, refs, True, False, "fail", "rejected_with_space_and_flag_clear", ref)
    return result(case_id, cp, refs, "accept|conservative_suppress", False, "unknown", "flag_unobserved", ref)


def run_async_fifo(oi, case_id="C1"):
    """32x8。独立queueとresetを外部順序ledgerで管理。同時edgeは共通pre、reset優先。DUT flagを唯一の正解にしない。"""
    pre = _precheck(oi, "async_fifo", case_id)
    if pre:
        return pre
    groups = _edge_groups(oi["events"])
    if groups is None:
        return [result(case_id, "phase", [], "pre<sample<post", None, "unknown", "invalid_phase_order", None)]
    init = oi["initialState"]
    local = init["mode"] == "local"
    invalid = _fifo_initial_violation(init, AFIFO_DEPTH, AFIFO_WIDTH, case_id)
    if invalid:
        return invalid
    q = deque(init.get("queue", []))
    acc = {"wclk": 0, "rclk": 0}
    out = []
    stop = False
    for g, (edge, evs) in enumerate(groups):
        if stop:
            break
        resets = [e for e in evs if "arst_n" in e["inputs"] and not e["inputs"]["arst_n"]]
        if resets:
            q.clear()
            acc = {"wclk": 0, "rclk": 0}
            for e in evs:
                ref = f"edge[{g}]"
                dom = e["domain"]
                sigs = ("wr_gray",) if dom == "wclk" else ("rd_gray", "rd_valid", "rd_data")
                for sig in sigs:
                    out.append(_cmp(case_id, f"reset.{sig}", ["REQ-AF-006"], 0, e["observedHandshake"].get(sig), ref))
            continue
        pre_len = len(q)
        pops, pushes = [], []
        for e in evs:
            ref = f"edge[{g}]"
            dom, inp, obs = e["domain"], e["inputs"], e["observedHandshake"]
            if dom not in ("wclk", "rclk"):
                out.append(result(case_id, "domain", [], "wclk|rclk", dom, "unknown", "unknown_domain", ref))
                stop = True
                break
            if dom == "wclk":
                wr = bool(inp.get("wr_en"))
                if wr and not (type(inp.get("wr_data")) is int and 0 <= inp["wr_data"] < (1 << AFIFO_WIDTH)):
                    out.append(_violation(case_id, "wr_data", ["REQ-AF-001"], inp.get("wr_data"), ref))
                    stop = True
                    break
                r = _afifo_local_accept(case_id, "wr_accept", wr, pre_len >= AFIFO_DEPTH, obs.get("w_ready"),
                                        obs.get("wr_accept"), obs.get("full"), ref, ["REQ-AF-001"])
                out.append(r)
                if obs.get("full") is False and pre_len >= AFIFO_DEPTH:
                    out.append(result(case_id, "full_flag", ["REQ-AF-004"], True, False, "fail", "flag_clear_while_full", ref))
                if wr and pre_len < AFIFO_DEPTH:
                    if obs.get("wr_accept") is None:
                        out.append(result(case_id, "ledger", [], "observed accept", None, "unknown",
                                          "ledger_unknown_after_unobserved_accept", ref))
                        stop = True
                        break
                    if obs.get("wr_accept"):
                        pushes.append(inp["wr_data"])
                        acc["wclk"] += 1
                if "wr_gray" in obs:
                    out.append(result(case_id, "wr_gray", ["REQ-AF-002"], None, None, "unknown", "pointer base unknown in local-state test", ref)
                               if local else _cmp(case_id, "wr_gray", ["REQ-AF-002"], _gray(acc["wclk"] % AFIFO_WRAP), obs["wr_gray"], ref))
            else:
                rd = bool(inp.get("rd_en"))
                out.append(_afifo_local_accept(case_id, "rd_accept", rd, pre_len == 0, obs.get("r_ready"),
                                               obs.get("rd_accept"), obs.get("empty"), ref, ["REQ-AF-001"]))
                if obs.get("empty") is False and pre_len == 0:
                    out.append(result(case_id, "empty_flag", ["REQ-AF-004"], True, False, "fail", "flag_clear_while_empty", ref))
                if rd and pre_len > 0:
                    if obs.get("rd_accept") is None:
                        out.append(result(case_id, "ledger", [], "observed accept", None, "unknown",
                                          "ledger_unknown_after_unobserved_accept", ref))
                        stop = True
                        break
                    if obs.get("rd_accept"):
                        out.append(_cmp(case_id, "rd_data", ["REQ-AF-005"], q[len(pops)], obs.get("rd_data"), ref))
                        pops.append(1)
                        acc["rclk"] += 1
                if "rd_gray" in obs:
                    out.append(result(case_id, "rd_gray", ["REQ-AF-002"], None, None, "unknown", "pointer base unknown in local-state test", ref)
                               if local else _cmp(case_id, "rd_gray", ["REQ-AF-002"], _gray(acc["rclk"] % AFIFO_WRAP), obs["rd_gray"], ref))
            if "sync_stages" in obs:
                out.append(_cmp(case_id, "sync_stages", ["REQ-AF-003"], AFIFO_SYNC_STAGES, obs["sync_stages"], ref))
            if obs.get("first_stage_used"):
                out.append(result(case_id, "first_stage_used", ["REQ-AF-003"], False, True, "fail", "first_stage_direct_use", ref))
        for _ in pops:
            q.popleft()
        q.extend(pushes)
    return out + _tbd_results(case_id, oi, TBD_ASYNC_FIFO)


def run_axi_write_arbiter(oi, case_id="C1"):
    """2 initiator, 1 outstanding, INCR。accepted AW/owner/target AW済み/W数/B完了を独立ledgerで管理。"""
    pre = _precheck(oi, "axi_write_arbiter", case_id)
    if pre:
        return pre
    if oi["initialState"]["mode"] != "reset":
        return [result(case_id, "initialState", [], "reset", "local", "unknown", "local_initial_state_unspecified", None)]
    st = {"state": "IDLE", "owner": None, "pay": None, "beats": 0, "rr": 0}
    out = []
    for i, ev in enumerate(oi["events"]):
        ref = f"event[{i}]"
        inp, obs = ev["inputs"], ev["observedHandshake"]
        if inp.get("rst"):
            st.update(state="IDLE", owner=None, pay=None, beats=0, rr=0)
            out.append(_cmp(case_id, "reset.t_awvalid", ["REQ-AWA-007"], False, obs.get("t_awvalid"), ref))
            continue
        awv, wv = inp.get("awvalid", [0, 0]), inp.get("wvalid", [0, 0])
        bready, tg = inp.get("bready", [0, 0]), inp.get("target", {})
        s, o = st["state"], st["owner"]
        aw_refs, w_refs, b_refs = ["REQ-AWA-001"], ["REQ-AWA-003"], ["REQ-AWA-005"]
        if s == "IDLE":
            reqs = [k for k in (0, 1) if awv[k]]
            sel = st["rr"] if len(reqs) == 2 else (reqs[0] if reqs else None)
            for k in reqs:
                out.append(_cmp(case_id, f"awready[{k}]", aw_refs, k == sel, _idx(obs, "awready", k), ref))
            out.append(_cmp(case_id, "t_awvalid", ["REQ-AWA-002"], False, obs.get("t_awvalid"), ref))
            for k in (0, 1):
                out.append(_cmp(case_id, f"w_accept[{k}]", w_refs, False,
                                None if _idx(obs, "wready", k) is None else bool(wv[k] and obs["wready"][k]), ref))
            if sel is not None:
                pay = dict(inp.get("aw", [{}, {}])[sel])
                if not isinstance(pay.get("len"), int) or pay["len"] < 0:
                    out.append(_violation(case_id, "awlen", aw_refs, pay.get("len"), ref))
                    break
                st.update(state="AW_PENDING", owner=sel, pay=pay, beats=0)
        elif s == "AW_PENDING":
            out.append(_cmp(case_id, "t_awvalid", ["REQ-AWA-002"], True, obs.get("t_awvalid"), ref))
            out.append(_cmp(case_id, "t_aw", ["REQ-AWA-002"], st["pay"], obs.get("t_aw"), ref))
            for k in (0, 1):
                out.append(_cmp(case_id, f"aw_accept[{k}]", aw_refs, False,
                                None if _idx(obs, "awready", k) is None else bool(awv[k] and obs["awready"][k]), ref))
                out.append(_cmp(case_id, f"w_accept[{k}]", w_refs, False,
                                None if _idx(obs, "wready", k) is None else bool(wv[k] and obs["wready"][k]), ref))
            if tg.get("awready"):
                st["state"] = "WRITE"
        elif s == "WRITE":
            out.append(_cmp(case_id, f"wready[{o}]", w_refs, bool(tg.get("wready")), _idx(obs, "wready", o), ref))
            out.append(_cmp(case_id, f"wready[{1 - o}]", w_refs, False, _idx(obs, "wready", 1 - o), ref))
            if wv[o] and tg.get("wready"):
                st["beats"] += 1
                last = st["beats"] == st["pay"]["len"] + 1
                if bool(inp.get("wlast", [0, 0])[o]) != last:
                    out.append(_violation(case_id, "wlast", ["REQ-AWA-004"], inp.get("wlast"), ref))
                    break
                if last:
                    st["state"] = "RESP"
        else:
            for k in (0, 1):
                out.append(_cmp(case_id, f"w_accept[{k}]", w_refs, False,
                                None if _idx(obs, "wready", k) is None else bool(wv[k] and obs["wready"][k]), ref))
                out.append(_cmp(case_id, f"aw_accept[{k}]", aw_refs, False,
                                None if _idx(obs, "awready", k) is None else bool(awv[k] and obs["awready"][k]), ref))
            out.append(_cmp(case_id, f"bvalid[{o}]", b_refs, bool(tg.get("bvalid")), _idx(obs, "bvalid", o), ref))
            out.append(_cmp(case_id, f"bvalid[{1 - o}]", b_refs, False, _idx(obs, "bvalid", 1 - o), ref))
            out.append(_cmp(case_id, "t_bready", b_refs, bool(bready[o]), obs.get("t_bready"), ref))
            if tg.get("bvalid") and tg.get("bid") != st["pay"].get("id"):
                out.append(_violation(case_id, "bid", ["REQ-AWA-005"], tg.get("bid"), ref))
                break
            if tg.get("bvalid") and bready[o]:
                st.update(state="IDLE", owner=None, pay=None, beats=0, rr=(o + 1) % 2)
    return out + _tbd_results(case_id, oi, TBD_AXI)


MSHR_ENTRIES = 4
MSHR_WAITERS = 2


def run_l2_mshr(oi, case_id="C1"):
    """2 bank/共有4 entry/各2 waiter。line map・waiter queue・cmd/response ledgerを管理しpre状態で判定。"""
    pre = _precheck(oi, "l2_mshr", case_id)
    if pre:
        return pre
    if oi["initialState"]["mode"] != "reset":
        return [result(case_id, "initialState", [], "reset", "local", "unknown", "local_initial_state_unspecified", None)]
    fresh = lambda: [{"state": "FREE", "line": None, "waiters": [], "sent": False, "data": None} for _ in range(MSHR_ENTRIES)]
    E, hold_cmd, hold_resp = fresh(), None, None
    out = []
    for i, ev in enumerate(oi["events"]):
        ref = f"event[{i}]"
        inp, obs = ev["inputs"], ev["observedHandshake"]
        if inp.get("rst"):
            E, hold_cmd, hold_resp = fresh(), None, None
            continue
        req, rf = inp.get("req") or {}, inp.get("refill") or {}
        alloc = merge = None
        if req.get("valid"):
            same = [k for k, e in enumerate(E) if e["state"] != "FREE" and e["line"] == req["line"]]
            free = [k for k, e in enumerate(E) if e["state"] == "FREE"]
            if same:
                e = E[same[0]]
                ok = e["state"] == "WAIT" and len(e["waiters"]) < MSHR_WAITERS
                merge = same[0] if ok else None
            else:
                ok = bool(free)
                if ok:
                    alloc = free[0]
            out.append(_cmp(case_id, "req_accept", ["REQ-MSHR-002", "REQ-MSHR-003"], ok, obs.get("req_accept"), ref))
            if alloc is not None and obs.get("alloc_entry") is not None:
                oe = obs["alloc_entry"]
                if oe == alloc:
                    out.append(result(case_id, "alloc_entry", ["REQ-MSHR-002"], alloc, oe, "pass", "match", ref))
                elif oe in free:
                    out.append(result(case_id, "alloc_entry", ["REQ-MSHR-002"], alloc, oe, "unknown",
                                      "lowest_free_is_evaluation_proposal", ref))
                    alloc = oe
                else:
                    out.append(result(case_id, "alloc_entry", ["REQ-MSHR-001"], free, oe, "fail", "entry_not_free", ref))
        cands = [hold_cmd] if hold_cmd is not None else [k for k, e in enumerate(E) if e["state"] == "WAIT" and not e["sent"]]
        out.append(_cmp(case_id, "cmd_valid", ["REQ-MSHR-004"], bool(cands), obs.get("cmd_valid"), ref))
        chosen = None
        if cands:
            oe = obs.get("cmd_entry")
            if len(cands) == 1:
                chosen = cands[0]
                out.append(_cmp(case_id, "cmd_entry", ["REQ-MSHR-004"], chosen, oe, ref))
            elif oe is None:
                out.append(result(case_id, "cmd_entry", ["REQ-MSHR-004"], cands, None, "unknown", "unobserved", ref))
            elif oe not in cands:
                out.append(result(case_id, "cmd_entry", ["REQ-MSHR-004"], cands, oe, "fail", "not_a_candidate", ref))
            else:
                chosen = oe
                out.append(result(case_id, "cmd_entry", ["REQ-MSHR-004"], cands, oe, "unknown", "round_robin_pointer_unspecified", ref))
        sent_k = chosen if chosen is not None and inp.get("cmd_ready") else None
        hold_cmd = chosen if chosen is not None and sent_k is None else None
        refill_k = None
        if rf.get("valid"):
            k = rf.get("entry")
            if not (isinstance(k, int) and 0 <= k < MSHR_ENTRIES and E[k]["state"] == "WAIT" and E[k]["sent"]):
                out.append(_violation(case_id, "refill", ["REQ-MSHR-004"], rf, ref))
                break
            refill_k = k
        rc = [hold_resp] if hold_resp is not None else [k for k, e in enumerate(E) if e["state"] == "RESPOND"]
        out.append(_cmp(case_id, "resp_valid", ["REQ-MSHR-005"], bool(rc), obs.get("resp_valid"), ref))
        rk = None
        if rc:
            if len(rc) == 1:
                rk = rc[0]
            elif obs.get("resp_entry") in rc:
                rk = obs["resp_entry"]
                out.append(result(case_id, "resp_entry", ["REQ-MSHR-005"], rc, rk, "unknown", "response_selection_unspecified", ref))
            else:
                out.append(result(case_id, "resp_entry", ["REQ-MSHR-005"], rc, obs.get("resp_entry"),
                                  "unknown" if obs.get("resp_entry") is None else "fail",
                                  "unobserved" if obs.get("resp_entry") is None else "not_a_candidate", ref))
                break
            out.append(_cmp(case_id, "resp_id", ["REQ-MSHR-005"], E[rk]["waiters"][0], obs.get("resp_id"), ref))
            out.append(_cmp(case_id, "resp_data", ["REQ-MSHR-005"], E[rk]["data"], obs.get("resp_data"), ref))
        hold_resp = rk if rk is not None and not inp.get("resp_ready") else None
        if alloc is not None:
            E[alloc].update(state="WAIT", line=req["line"], waiters=[req["id"]], sent=False, data=None)
        if merge is not None:
            E[merge]["waiters"].append(req["id"])
        if sent_k is not None:
            E[sent_k]["sent"] = True
        if refill_k is not None:
            E[refill_k].update(state="RESPOND", data=rf.get("data"))
        if rk is not None and inp.get("resp_ready"):
            E[rk]["waiters"].pop(0)
            if not E[rk]["waiters"]:
                E[rk].update(state="FREE", line=None, sent=False, data=None)
    return out + _tbd_results(case_id, oi, TBD_MSHR)


NOC_VCS = 2
NOC_CREDIT = 4


def run_noc(oi, case_id="C1"):
    """2 input x 2 VC, 1 output, 各VC容量4。VC別credit ledgerとpacket ownerを管理。pre credit>0のみ送信候補。"""
    pre = _precheck(oi, "noc", case_id)
    if pre:
        return pre
    if oi["initialState"]["mode"] != "reset":
        return [result(case_id, "initialState", [], "reset", "local", "unknown", "local_initial_state_unspecified", None)]
    credit, owner, pending = [NOC_CREDIT] * NOC_VCS, None, None
    out = []
    for i, ev in enumerate(oi["events"]):
        ref = f"event[{i}]"
        inp, obs = ev["inputs"], ev["observedHandshake"]
        if inp.get("rst"):
            credit, owner, pending = [NOC_CREDIT] * NOC_VCS, None, None
            out += _cmp_list(case_id, "reset.credit", ["REQ-NOC-001"], credit, obs.get("credit"), ref)
            continue
        raw_fronts = inp.get("fronts", [])
        returns = inp.get("returns", [0, 0])
        # An invalid stimulus must not alias two front flits or index a different VC.
        valid_fronts = isinstance(raw_fronts, (list, tuple)) and all(
            isinstance(f, dict) and type(f.get("input")) is int and 0 <= f["input"] < 2
            and type(f.get("vc")) is int and 0 <= f["vc"] < NOC_VCS for f in raw_fronts)
        if valid_fronts:
            fronts = {(f["input"], f["vc"]): f for f in raw_fronts}
            valid_fronts = len(fronts) == len(raw_fronts)
        if not valid_fronts:
            out.append(_violation(case_id, "fronts", ["REQ-NOC-003"], raw_fronts, ref))
            break
        if not (isinstance(returns, (list, tuple)) and len(returns) == NOC_VCS
                and all(type(v) is int and v >= 0 for v in returns)):
            out.append(_violation(case_id, "returns", ["REQ-NOC-002"], returns, ref))
            break
        bad = [k for k, f in fronts.items() if f.get("kind") not in ("head", "body", "tail", "single")
               or (f["kind"] in ("body", "tail")) != (k == owner)]
        if bad:
            out.append(_violation(case_id, "flit_kind", ["REQ-NOC-003"], [fronts[k] for k in bad], ref))
            break
        if owner is not None:
            cands = [owner] if owner in fronts and credit[owner[1]] > 0 else []
        elif pending is not None:
            if pending not in fronts:
                out.append(_violation(case_id, "pending_withdrawn", ["REQ-NOC-006"], pending, ref))
                break
            cands = [pending]
        else:
            cands = sorted(k for k in fronts if credit[k[1]] > 0)
        out.append(_cmp(case_id, "out_valid", ["REQ-NOC-002", "REQ-NOC-003"], bool(cands), obs.get("out_valid"), ref))
        chosen = None
        if cands:
            oc = (obs.get("out_input"), obs.get("out_vc"))
            if len(cands) == 1:
                chosen = cands[0]
                out.append(_cmp(case_id, "out_sel", ["REQ-NOC-004"], list(chosen),
                                None if None in oc else list(oc), ref))
            elif None in oc:
                out.append(result(case_id, "out_sel", ["REQ-NOC-003"], [list(c) for c in cands], None, "unknown", "unobserved", ref))
            elif oc not in cands:
                out.append(result(case_id, "out_sel", ["REQ-NOC-003"], [list(c) for c in cands], list(oc), "fail", "not_a_candidate", ref))
            else:
                chosen = oc
                out.append(result(case_id, "out_sel", ["REQ-NOC-003"], [list(c) for c in cands], list(oc), "unknown",
                                  "round_robin_pointer_unspecified", ref))
        sent = chosen if chosen is not None and inp.get("out_ready") else None
        op = obs.get("pop")
        observed_pop = (None if op is None else
                        [list(p) for p in op] if isinstance(op, (list, tuple)) and
                        all(isinstance(p, (list, tuple)) for p in op) else op)
        out.append(_cmp(case_id, "pop", ["REQ-NOC-006"], [list(sent)] if sent else [], observed_pop, ref))
        for v in range(NOC_VCS):
            s = 1 if sent and sent[1] == v else 0
            if credit[v] + returns[v] - s > NOC_CREDIT:
                out.append(_violation(case_id, f"credit_return[{v}]", ["REQ-NOC-002"], returns[v], ref))
                return out + _tbd_results(case_id, oi, TBD_NOC)
            if credit[v] == NOC_CREDIT and returns[v] and s:
                out.append(result(case_id, f"credit_reachability[{v}]", ["REQ-NOC-002"], None, None, "unknown",
                                  "arithmetic_only; reachability depends on environment ledger", ref))
            credit[v] += returns[v] - s
        if sent:
            kind = fronts[sent]["kind"]
            owner = sent if kind == "head" else (None if kind in ("tail", "single") else owner)
            pending = None
        else:
            pending = chosen if owner is None else None
        out += _cmp_list(case_id, "credit", ["REQ-NOC-002"], credit, obs.get("credit"), ref)
    return out + _tbd_results(case_id, oi, TBD_NOC)


ORACLE_RUNNERS = {"async_fifo": run_async_fifo, "axi_write_arbiter": run_axi_write_arbiter,
                  "l2_mshr": run_l2_mshr, "noc": run_noc}


def run_oracle(oi, case_id="C1"):
    """未実装/未知のfixtureは決して pass にせず not_run を返す。"""
    problems = validate_input(oi)
    if problems:
        return [result(case_id, "input", [], "valid OracleInput", problems, "unknown", "invalid_input", None)]
    fid = oi.get("fixtureId")
    if fid == "sync_fifo":
        return run_sync_fifo(oi, case_id)
    if fid in ORACLE_RUNNERS:
        return ORACLE_RUNNERS[fid](oi, case_id)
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
    if any(r.get("environmentViolation") for r in control_results):
        return {"id": mutant["id"], "verdict": "invalid", "reason": "control_environment_violation"}
    if any(r["status"] == "fail" for r in control_results):
        return {"id": mutant["id"], "verdict": "invalid", "reason": "control_failed"}
    if summarize(control_results)["overall"] != "pass":
        return {"id": mutant["id"], "verdict": "unknown", "reason": "control_not_passed"}
    if mutant.get("compiled") is not True:
        return {"id": mutant["id"], "verdict": "compile_error", "reason": "not_killed"}
    res = mutant.get("results") or []
    if not res or all(r["status"] == "not_run" for r in res):
        return {"id": mutant["id"], "verdict": "not_run", "reason": "no_results"}
    if any(r.get("environmentViolation") for r in res):
        return {"id": mutant["id"], "verdict": "invalid", "reason": "mutant_environment_violation"}
    hit = [r for r in res if r["status"] == "fail" and r["checkpointId"] == mutant["intendedCheckpoint"]]
    if hit:
        return {"id": mutant["id"], "verdict": "killed", "reason": "intended_checkpoint_failed"}
    if any(r["status"] == "fail" for r in res):
        return {"id": mutant["id"], "verdict": "killed_other_checkpoint", "reason": "unintended_checkpoint"}
    if any(r["status"] in ("unknown", "not_run") for r in res):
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
    approval = scenario.get("independentApproval")
    approved = (isinstance(approval, dict) and approval.get('decision') == 'approved'
                and approval.get('actorType') == 'human' and bool(scenario.get('authorRef'))
                and bool(approval.get('reviewerRef')) and approval['reviewerRef'] != scenario['authorRef']
                and bool(scenario.get('specDigest')) and approval.get('specDigest') == scenario['specDigest'])
    executed = bool(scenario.get("runManifestRef"))
    return {"id": scenario.get("id"), "gold": "approved" if approved else "candidate",
            "executed": executed, "acceptance": "pending_independent_review"}


SCENARIO_COUNT = 33
SCENARIO_SPECS = {"sync_fifo": "examples/sync_fifo/specs/fifo.md",
                  "async_fifo": "examples/async_fifo/specs/async_fifo.md",
                  "axi_write_arbiter": "examples/axi_write_arbiter/specs/axi_write_arbiter.md",
                  "l2_mshr": "examples/l2_mshr/specs/l2_mshr.md",
                  "noc": "examples/noc_credit/specs/noc_credit.md"}


def collate_scenarios(scenarios, root=None):
    """33シナリオ候補を5 IPの仕様原文と照合する。シナリオ={id,ip,specRef,specQuote,specDigest?}。
    原文に引用が無ければ mismatch、引用が無ければ unknown。承認済み扱いにはしない。データ不足は complete=False。"""
    import hashlib
    from pathlib import Path
    base = Path(root) if root else RESOURCE_ROOT
    texts = {}
    for ip, rel in SCENARIO_SPECS.items():
        p = base / rel
        if p.is_file():
            raw = p.read_bytes()
            texts[ip] = (" ".join(raw.decode("utf-8").split()), hashlib.sha256(raw).hexdigest())
    rows, seen = [], set()
    for sc in scenarios or []:
        ip, sid = sc.get("ip"), sc.get("id")
        if not sid or sid in seen:
            col, why = "mismatch", "missing_or_duplicate_id"
        elif ip not in SCENARIO_SPECS:
            col, why = "mismatch", "unknown_ip"
        elif ip not in texts:
            col, why = "unknown", "spec_file_missing"
        elif not sc.get("specQuote") or not sc.get("specRef"):
            col, why = "unknown", "no_spec_quote"
        else:
            text, digest = texts[ip]
            if sc.get("specDigest") and sc["specDigest"] != digest:
                col, why = "mismatch", "spec_digest_changed"
            elif sc["specRef"] not in text:
                col, why = "mismatch", "specRef_not_in_spec"
            elif " ".join(sc["specQuote"].split()) not in text:
                col, why = "mismatch", "quote_not_in_spec"
            else:
                col, why = "verified", "quote_found"
        seen.add(sid)
        rows.append({**scenario_candidate_status(sc), "ip": ip, "collation": col, "reason": why})
    ips = {r["ip"] for r in rows}
    missing_ips = [ip for ip in SCENARIO_SPECS if ip not in ips]
    count_ok = len(rows) == SCENARIO_COUNT
    if not rows:
        status = "unknown"
    elif count_ok and not missing_ips and all(r["collation"] == "verified" for r in rows):
        status = "candidates_verified"
    else:
        status = "incomplete"
    return {"status": status, "count": len(rows), "expected": SCENARIO_COUNT, "missingIps": missing_ips,
            "scenarios": rows, "acceptance": "pending_independent_review"}
