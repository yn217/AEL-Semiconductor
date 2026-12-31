"""Expand a spec-side datapath/numeric description into combination-exploration candidates (doc 38 §8.3).

Input is a neutral dict taken from the specification (never from RTL). Output items are candidates
(reviewState=candidate, generated=True); none is executed, approved or verified. Value, valid, tag, hold and
exception are SEPARATE expectation channels. A channel the spec does not state is None with state 'unknown' -
nothing is inferred from RTL. Every candidate is either 'unexplored' or 'out_of_scope' (with a reason); this
module never reports 'explored'. Candidates carry the 33-35 combination operands and 09 obligation refs.
"""
from hashlib import sha256
import json

from sael.core.datapath_numeric import ERROR_METRICS, shift_right_nearest_even

CHANNELS = ('value', 'valid', 'tag', 'hold', 'exception')
FLOAT_SPECIAL_VALUES = ('nan', 'inf', 'subnormal', 'signed_zero')
PIPELINE_RULES = (('accept_stall', 'stallRule', ('accept', 'stall'), 'stall'),
                  ('valid_flush', 'flushRule', ('valid', 'flush'), 'flush'),
                  ('reset_output', 'resetRule', ('reset', 'output_present'), 'reset'))
UNSTATED_DIMENSIONS = (('operand', 'boundary_value'), ('result', 'overflow'), ('accumulateLengths', 'accumulate_length'),
                       ('rounding', 'rounding_tie'), ('lanes', 'mask_lane'), ('float', 'float_special'),
                       ('errorBudget', 'error_metric'))
GENERATED_KINDS = ({kind for _, kind in UNSTATED_DIMENSIONS} | {'carry', 'sign_combination', 'continuous_input',
                    'accumulate_boundary',
                    'lane_order', 'zero_reference', 'unstated_dimension'} | {r[0] for r in PIPELINE_RULES})


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def _is_int(v):
    return type(v) is int


def round_shift_nearest_even(value, shift):
    _need(_is_int(value) and _is_int(shift) and shift >= 0, 'value and shift must be integers, shift >= 0')
    return shift_right_nearest_even(value, shift)


def _range(fmt):
    w = fmt['width']
    return (-(1 << (w - 1)), (1 << (w - 1)) - 1) if fmt['signed'] else (0, (1 << w) - 1)


def _apply_overflow(value, fmt, policy):
    lo, hi = _range(fmt)
    if lo <= value <= hi:
        return value
    if policy == 'saturate':
        return hi if value > hi else lo
    if policy == 'wrap':
        wrapped = value % (1 << fmt['width'])
        return wrapped - (1 << fmt['width']) if fmt['signed'] and wrapped > hi else wrapped
    return None


def _validate_format(fmt, label):
    _need(isinstance(fmt, dict) and _is_int(fmt.get('width')) and fmt['width'] >= 1 and type(fmt.get('signed')) is bool,
          label + ' needs integer width >= 1 and boolean signed')


def _cand(kind, scope, operands, expect, obligations, anchors, status='unexplored', reason=None):
    channels = {ch: dict(state='stated' if ch in expect else 'unknown', value=expect.get(ch)) for ch in CHANNELS}
    seed = json.dumps([kind, scope], sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return dict(id='NXP-' + sha256(seed.encode()).hexdigest()[:16].upper(), kind=kind, scope=scope,
                combination=dict(operands=operands), expectations=channels,
                obligationRefs=sorted(obligations.get(kind, [])), sourceAnchorRefs=sorted(anchors or []),
                explorationState=status, reason=reason, reviewState='candidate', generated=True)


def numeric_candidates(spec, profile=None):
    """With spec['profiles'] ({profileId: overrides}), the overrides of `profile` replace top-level keys.
    A profile the spec does not define yields candidates whose channels are all unknown (nothing guessed)."""
    _need(isinstance(spec, dict), 'Spec must be an object')
    profiles = spec.get('profiles')
    _need(profiles is None or isinstance(profiles, dict), 'profiles must be an object')
    base = {k: v for k, v in spec.items() if k != 'profiles'}
    if profiles is None:
        return _tag(_numeric_candidates(base), profile, spec.get('version'), None)
    if profile not in profiles:
        items = _numeric_candidates(base)
        for c in items:
            c['expectations'] = {ch: dict(state='unknown', value=None) for ch in CHANNELS}
            c['explorationState'] = 'unexplored'
            c['reason'] = 'profile is not defined in the spec'
        return _tag(items, profile, spec.get('version'), 'profile is not defined in the spec')
    _need(isinstance(profiles[profile], dict), 'profile overrides must be an object')
    return _tag(_numeric_candidates(dict(base, **profiles[profile])), profile, spec.get('version'), None)


def _tag(items, profile, version, unknown_reason):
    for c in items:
        c['profileId'], c['specVersion'], c['profileUnknownReason'] = profile, version, unknown_reason
        identity = [c['kind'], c['scope'], c['combination'], profile, version, c['sourceAnchorRefs']]
        seed = json.dumps(identity, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        c['id'] = 'NXP-' + sha256(seed.encode()).hexdigest()[:16].upper()
    return items


def _numeric_candidates(spec):
    out, anchors, obligations = [], spec.get('sourceAnchors'), spec.get('obligationMap') or {}
    _need(isinstance(obligations, dict), 'obligationMap must be an object')
    excluded = {}
    for item in spec.get('outOfScope', []):
        _need(isinstance(item, dict) and isinstance(item.get('kind'), str) and item.get('reason'),
              'Each outOfScope entry needs kind and a non-empty reason')
        _need(item['kind'] in GENERATED_KINDS, 'outOfScope kind is not a known candidate kind: ' + item['kind'])
        excluded[item['kind']] = item['reason']

    def add(kind, scope, operands, expect):
        if kind in excluded:
            out.append(_cand(kind, scope, operands, {}, obligations, anchors, 'out_of_scope', excluded[kind]))
        else:
            out.append(_cand(kind, scope, operands, expect, obligations, anchors))

    operand, result, policy = spec.get('operand'), spec.get('result'), spec.get('overflowPolicy')
    if operand is not None:
        _validate_format(operand, 'operand')
    if result is not None:
        _validate_format(result, 'result')
    stated_sum = spec.get('operation') == 'sum_of_products'
    lo, hi = _range(operand) if operand is not None else (None, None)
    if operand is not None:
        for name, v in (('min', lo), ('min_plus_one', lo + 1), ('max_minus_one', hi - 1), ('max', hi), ('zero', 0),
                        ('plus_one', 1), ('minus_one', -1)):
            if not lo <= v <= hi:
                out.append(_cand('boundary_value', dict(name=name, value=v), ['operand'], {}, obligations, anchors,
                                 'out_of_scope', 'value is not representable in the operand format'))
            else:
                add('boundary_value', dict(name=name, value=v), ['operand'], {})
        for name, v in (('above_max', hi + 1), ('below_min', lo - 1)):
            expect = {}
            if result is not None and policy in ('saturate', 'wrap'):
                expect['value'] = _apply_overflow(v, result, policy)
            add('overflow', dict(name=name, mathematicalValue=v, policy=policy), ['operand', 'result'], expect)
        for a, b in ((x, y) for x in (lo, hi) for y in (lo, hi)):
            add('sign_combination', dict(a=a, b=b), ['operand'], {'value': a * b} if stated_sum else {})
        result_range = _range(result) if result is not None else None
        for a, b in ((hi, 1), (hi, hi), (lo, -1), (lo, lo)):
            if not lo <= b <= hi:
                out.append(_cand('carry', dict(a=a, b=b), ['operand'], {}, obligations, anchors, 'out_of_scope',
                                 'addend is not representable in the operand format'))
                continue
            expect = {}
            if result_range is not None and stated_sum:
                expect['value'] = dict(sum=a + b, fitsResult=result_range[0] <= a + b <= result_range[1])
            add('carry', dict(a=a, b=b), ['operand'], expect)
    if result is not None:
        rlo, rhi = _range(result)
        for name, v in (('result_above_max', rhi + 1), ('result_below_min', rlo - 1)):
            expect = {'value': _apply_overflow(v, result, policy)} if policy in ('saturate', 'wrap') else {}
            add('overflow', dict(name=name, mathematicalValue=v, policy=policy), ['result'], expect)
    for n in spec.get('accumulateLengths', []):
        _need(_is_int(n) and n >= 1, 'accumulateLengths must be positive integers')
        expect = {}
        if operand is not None and result is not None and stated_sum:
            products = (lo * lo, lo * hi, hi * hi)
            low, high = n * min(products), n * max(products)
            result_low, result_high = _range(result)
            expect['value'] = dict(worstCaseMagnitude=max(abs(low), abs(high)),
                                   fitsResult=result_low <= low and high <= result_high)
        add('accumulate_length', dict(length=n), ['operand', 'result'], expect)
        for pattern, v in (('all_max', hi), ('all_min', lo)):
            expect = {'value': n * v * v} if operand is not None and stated_sum else {}
            add('continuous_input', dict(length=n, pattern=pattern), ['operand'], expect)
        if operand is not None and stated_sum:
            # The negative extreme uses opposite signs, which neither all-min
            # nor all-max products exercise. Keep the mathematical sum separate
            # from the result format's representability.
            products = [('min_product', lo, hi), ('max_product', lo, lo)]
            if not operand['signed']:
                products = [('min_product', lo, lo), ('max_product', hi, hi)]
            for name, a, b in products:
                value = n * a * b
                expect = dict(value=value)
                if result is not None:
                    rlo, rhi = _range(result)
                    expect['value'] = dict(mathematicalValue=value, fitsResult=rlo <= value <= rhi)
                add('accumulate_boundary', dict(length=n, name=name, a=a, b=b), ['operand', 'result'], expect)

    rounding = spec.get('rounding')
    if rounding is not None:
        _need(isinstance(rounding, dict) and _is_int(rounding.get('shift')) and rounding['shift'] >= 1,
              'rounding needs integer shift >= 1')
        s = rounding['shift']
        half = 1 << (s - 1)
        signs = (1, -1) if operand and operand['signed'] else (1,)
        seen = set()
        for q in (0, 1, 2):
            tie = q * (1 << s) + half
            for delta in (-1, 0, 1):
                for sign in signs:
                    v = sign * (tie + delta)
                    if v in seen:
                        continue
                    seen.add(v)
                    expect = {}
                    if rounding.get('mode') == 'nearest_even':
                        expect['value'] = round_shift_nearest_even(v, s)
                    add('rounding_tie', dict(input=v, shift=s, mode=rounding.get('mode'), tieOffset=delta,
                                             quotientParity=q % 2), ['operand'], expect)

    lanes = spec.get('lanes')
    if lanes is not None:
        _need(_is_int(lanes) and lanes >= 1, 'lanes must be a positive integer')
        for m in sorted({0, (1 << lanes) - 1} | {1 << i for i in range(lanes)}):
            add('mask_lane', dict(mask=m, lanes=lanes), ['mask', 'lane'], {})
        for i in range(lanes):
            add('lane_order', dict(lane=i, lanes=lanes), ['lane'], {})

    flt = spec.get('float')
    if flt is not None:
        _need(isinstance(flt, dict) and isinstance(flt.get('specialValues'), list)
              and all(v in FLOAT_SPECIAL_VALUES for v in flt['specialValues']),
              'float needs specialValues from ' + ', '.join(FLOAT_SPECIAL_VALUES))
        for sv in flt['specialValues']:
            add('float_special', dict(value=sv), ['result'], {})

    budget = spec.get('errorBudget')
    if budget is not None:
        _need(isinstance(budget, dict) and budget.get('metric') in ERROR_METRICS,
              'errorBudget needs metric abs, rel, ulp or bit_exact')
        add('error_metric', dict(metric=budget['metric']), ['result'], {})
        if budget['metric'] == 'rel':
            add('zero_reference', dict(reference=0, policy=budget.get('zeroReferencePolicy')), ['result'], {})
    pipe = spec.get('pipeline')
    _need(pipe is None or isinstance(pipe, dict), 'pipeline must be an object')
    if pipe is not None or out:
        pipe = pipe or {}
        for kind, rule_key, ops, trigger in PIPELINE_RULES:
            rule = pipe.get(rule_key)
            _need(rule is None or isinstance(rule, dict), rule_key + ' must be an object')
            expect = {k: rule[k] for k in CHANNELS if k in rule} if rule else {}
            for first in (0, 1):
                for second in (0, 1):
                    scope = dict(rule=rule_key, stated=bool(expect), **{ops[0]: first, ops[1]: second})
                    applies = scope[trigger] == 1
                    add(kind, scope, list(ops), expect if applies else {})
    if not out:
        out.append(_cand('unclassified', dict(reason='spec states no numeric section'), [], {}, obligations, anchors))
    else:
        missing = sorted(set(excluded) - {c['kind'] for c in out})
        _need(not missing, 'outOfScope kind is not generated for this spec: ' + ', '.join(missing))
        for dimension, kind in UNSTATED_DIMENSIONS:
            if spec.get(dimension) is None:
                out.append(_cand('unstated_dimension', dict(dimension=dimension, expectedKind=kind), [], {},
                                 obligations, anchors, 'unexplored', 'spec does not state ' + dimension))
    return sorted(out, key=lambda r: (r['kind'], json.dumps(r['scope'], sort_keys=True)))


def coverage_summary(candidates):
    states = {}
    for c in candidates:
        states[c['explorationState']] = states.get(c['explorationState'], 0) + 1
    return dict(states=states, unmappedToObligation=sorted(c['id'] for c in candidates if not c['obligationRefs']),
                unknownChannels=sorted(c['id'] for c in candidates if c['explorationState'] == 'unexplored'
                                       and any(v['state'] == 'unknown' for v in c['expectations'].values())))
