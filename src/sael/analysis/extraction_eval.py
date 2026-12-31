"""SEC-029 requirement-extraction evaluator (candidate). Deterministic, no AI/API scoring."""
import hashlib
import json
import statistics

EVALUATOR_REVISION = 'EVAL-1'
METRIC_FIELDS = {'EVAL-004': 'condition', 'EVAL-006': 'action', 'EVAL-008': 'exception', 'EVAL-012': 'boundary'}


class EvalError(ValueError):
    pass


def metric(num, den, unresolved=0):
    """Ratio with explicit NA on zero denominator; bounds when unresolved items exist."""
    if den == 0:
        return {'numerator': num, 'denominator': 0, 'value': None, 'state': 'NA', 'reason': 'zero denominator',
                'unresolvedCount': unresolved}
    out = {'numerator': num, 'denominator': den, 'value': num / den, 'state': 'VALIDATED',
           'unresolvedCount': unresolved}
    if unresolved:
        out['state'] = 'UNRESOLVED'
        out['lower'] = num / den
        out['upper'] = min(num + unresolved, den) / den
    return out


def f1(recall, precision):
    r, p = recall['value'], precision['value']
    if r is None or p is None:
        return {'value': None, 'state': 'NA', 'reason': 'recall or precision is NA'}
    def harmonic(a, b):
        return 0.0 if a + b == 0 else 2 * a * b / (a + b)
    result = {'value': harmonic(r, p), 'state': 'VALIDATED'}
    if recall['state'] == 'UNRESOLVED' or precision['state'] == 'UNRESOLVED':
        result.update(state='UNRESOLVED',
                      lower=harmonic(recall.get('lower', r), precision.get('lower', p)),
                      upper=harmonic(recall.get('upper', r), precision.get('upper', p)))
    return result


def evaluate(gold, extracted, matches, run_id='EVR', dataset='GOLD'):
    """gold: [{id, fields:[..], severity}]; extracted: [{id, evidenceOk?, unsupported?}];
    matches: [{extracted, gold:[ids], state:MATCHED|AMBIGUOUS, fields:{goldId:{field:bool}}}]."""
    gold_by = {g['id']: g for g in gold}
    ext_ids = [e['id'] for e in extracted]
    ext_by = {e['id']: e for e in extracted}
    if len(gold_by) != len(gold) or len(ext_by) != len(extracted):
        raise EvalError('duplicate ids')
    credited, dup, field_seen = {}, set(), {}
    ext_ok, ambiguous_gold, ambiguous_ext = {}, set(), set()
    linked = set()
    for m in matches:
        if m.get('state', 'MATCHED') not in ('MATCHED', 'AMBIGUOUS'):
            raise EvalError('unknown match state')
        e = m['extracted']
        if e not in ext_by:
            raise EvalError(f'unknown extracted {e}')
        for g in m['gold']:
            if g not in gold_by:
                raise EvalError(f'unknown gold {g}')
        if m.get('state', 'MATCHED') == 'AMBIGUOUS':
            ambiguous_ext.add(e)
            ambiguous_gold.update(m['gold'])
            continue
        linked.update(m['gold'])
        good, any_new = True, False
        for g in m['gold']:
            need = gold_by[g].get('fields', [])
            got = m.get('fields', {}).get(g, {})
            for f in need:
                field_seen.setdefault((g, f), False)
                if got.get(f) is True:
                    field_seen[(g, f)] = True
            if g in credited:
                continue
            any_new = True
            if all(got.get(f) is True for f in need):
                credited[g] = e
            else:
                good = False
        if m['gold'] and not any_new:
            dup.add(e)
            good = False
        if not m['gold']:
            good = False
        ext_ok[e] = ext_ok.get(e, True) and good
    gold_n = len(gold)
    unres_gold = len(ambiguous_gold - set(credited))
    tp = len(credited)
    recall = metric(tp, gold_n, unres_gold)
    ok_ext = [e for e in ext_ids if e not in ambiguous_ext and ext_ok.get(e) and not ext_by[e].get('unsupported')
              and e not in dup]
    precision = metric(len(ok_ext), len(ext_ids), len(ambiguous_ext))
    unsupported = [e for e in ext_ids if ext_by[e].get('unsupported')]
    answered = linked | ambiguous_gold
    metrics = {
        'EVAL-001': recall, 'EVAL-002': precision, 'EVAL-003': f1(recall, precision),
        'EVAL-020': metric(sum(1 for e in ext_ids if ext_by[e].get('evidenceOk') is True and ext_ok.get(e)),
                           len(ext_ids), sum(1 for e in ext_ids if type(ext_by[e].get('evidenceOk')) is not bool)),
        'EVAL-023': metric(len(unsupported), len(ext_ids)),
        'EVAL-025': metric(len(dup), len(ext_ids)),
    }
    for mid, f in METRIC_FIELDS.items():
        targets = [g for g in gold_by if f in gold_by[g].get('fields', [])]
        metrics[mid] = metric(sum(1 for g in targets if field_seen.get((g, f))), len(targets))
    return {'evaluationRunId': run_id, 'datasetRevision': dataset, 'evaluatorRevision': EVALUATOR_REVISION,
            'metrics': metrics, 'answeredOnlyRecall': metric(tp, len(answered)),
            'counts': {'tp': tp, 'fn': gold_n - tp - unres_gold,
                       'fp': len(ext_ids) - len(ok_ext) - len(ambiguous_ext), 'unresolved': unres_gold},
            'unanswered': sorted(g for g in gold_by if g not in answered),
            'blockers': sorted(g for g in gold_by if gold_by[g].get('severity') == 'critical' and g not in credited),
            'matchedBy': credited}


def aggregate(results):
    """results: [{docId, ip, status, numerator, denominator}]. Failed runs score zero and are never dropped."""
    done = [r for r in results if r.get('status', 'DONE') == 'DONE']
    vals = {}
    for r in results:
        if r['denominator']:
            v = r['numerator'] / r['denominator'] if r in done else 0.0
            vals.setdefault(r['ip'], []).append(v)
    ip_macro = {ip: sum(v) / len(v) for ip, v in vals.items()}
    return {'micro': metric(sum(r['numerator'] for r in done), sum(r['denominator'] for r in results)),
            'macroByIp': ip_macro,
            'macro': sum(ip_macro.values()) / len(ip_macro) if ip_macro else None,
            'failedRuns': [r.get('docId') for r in results if r.get('status') == 'FAILED'],
            'runCount': len(results)}


def run_stats(values):
    return {'mean': statistics.mean(values), 'median': statistics.median(values), 'min': min(values),
            'max': max(values), 'stdev': statistics.pstdev(values), 'n': len(values)}


def paired_diff(a, b):
    """Per-document b - a; unpaired documents are reported, not dropped."""
    diffs = {d: b[d] - a[d] for d in sorted(set(a) & set(b))}
    return {'diffs': diffs, 'mean': statistics.mean(diffs.values()) if diffs else None,
            'unpaired': sorted(set(a) ^ set(b))}


def check_split_isolation(splits):
    """A document series may appear in only one of dev/tune/holdout."""
    seen = {}
    for name, series in splits.items():
        for s in series:
            if seen.setdefault(s, name) != name:
                raise EvalError(f'series {s} in both {seen[s]} and {name}')
    return True


def target_view(dataset):
    """Strip gold, mutations and answers before handing a dataset to the AI under evaluation."""
    banned = {'gold', 'expected', 'mutations', 'mutation', 'answers', 'groundTruth'}
    if isinstance(dataset, dict):
        return {k: target_view(v) for k, v in dataset.items() if k not in banned}
    if isinstance(dataset, list):
        return [target_view(v) for v in dataset]
    return dataset


def gate(quality, baseline=None, min_f1=None, budget=None, cost=None):
    """Independent gates; thresholds are unapproved, so absent ones are UNDECIDED rather than PASS."""
    f = quality['metrics']['EVAL-003']['value']
    base = baseline['metrics']['EVAL-003']['value'] if baseline else None
    uncertain = quality['metrics']['EVAL-003']['state'] != 'VALIDATED'
    base_uncertain = baseline and baseline['metrics']['EVAL-003']['state'] != 'VALIDATED'
    return {
        'blocker': 'FAIL' if quality['blockers'] else 'PASS',
        'minimum': 'UNDECIDED' if min_f1 is None or uncertain else ('PASS' if f >= min_f1 else 'FAIL'),
        'regression': 'UNDECIDED' if base is None or uncertain or base_uncertain else ('PASS' if f >= base else 'FAIL'),
        'budget': 'UNDECIDED' if budget is None or cost is None else ('PASS' if cost <= budget else 'FAIL'),
    }


def manifest(source_text, gold, config, result, raw_output, failures=(), resources=None):
    def h(o):
        return hashlib.sha256(json.dumps(o, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {'sourceHash': h(source_text), 'goldHash': h(gold), 'configHash': h(config),
            'evaluatorRevision': EVALUATOR_REVISION, 'rawOutputHash': h(raw_output), 'result': result,
            'failures': list(failures), 'resources': resources or 'UNKNOWN'}
