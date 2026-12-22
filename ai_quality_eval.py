"""AI candidate quality metrics (docs/88 section 7). Pure functions; no model calls."""
import re


def _rate(num, den):
    return dict(numerator=num, denominator=den, rate=None if den == 0 else num / den)


def role_recall(required, detected):
    req = set(required)
    return _rate(len(req & set(detected)), len(req))


def precision(detected, correct):
    det = set(detected)
    return _rate(len(det & set(correct)), len(det))


def duplicates(detected):
    return len(detected) - len(set(detected))


def span_iou(a, b):
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    inter = max(0, hi - lo)
    union = (a[1] - a[0]) + (b[1] - b[0]) - inter
    return None if union == 0 else inter / union


def hallucinated_ids(detected, known_ids):
    return sorted(set(detected) - set(known_ids))


def false_alarm_rate(control_cases, flagged_cases):
    return _rate(len(set(control_cases) & set(flagged_cases)), len(set(control_cases)))


def leaked_gold(context_text, gold_tokens):
    return sorted(t for t in set(gold_tokens) if t and re.search(re.escape(t), context_text))


def remaining(targets, returned_unique):
    return max(0, targets - len(set(returned_unique)))


def run_status(executed, passed):
    if not executed:
        return 'not_run'
    return 'pass' if passed else 'fail'


def compare_runs(baseline, candidate, gold_digest_a, gold_digest_b):
    if gold_digest_a != gold_digest_b:
        raise ValueError('gold digest differs; re-measure required')
    b, c = set(baseline), set(candidate)
    return dict(new_false_alarms=sorted(c - b), improved=sorted(b - c))


def evaluate(gold, detections, known_ids=()):
    """gold cases: {id, requiredRoles, control?}; detections: {caseId: {roles, ids}}. Absent case = unprocessed."""
    rows, missing, flagged, controls = [], [], [], []
    for c in gold['cases']:
        d = detections.get(c['id'])
        if c.get('control'):
            controls.append(c['id'])
            if d and d.get('roles'):
                flagged.append(c['id'])
            continue
        if d is None:
            missing.append(c['id'])
            continue
        rows.append(dict(id=c['id'], recall=role_recall(c['requiredRoles'], d['roles']),
                         duplicates=duplicates(d['roles']),
                         hallucinated=hallucinated_ids(d.get('ids', []), known_ids)))
    return dict(cases=rows, unprocessed=missing, unprocessedCount=len(missing),
                falseAlarm=false_alarm_rate(controls, flagged))
