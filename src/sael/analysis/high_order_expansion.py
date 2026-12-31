"""Paged M3 expansion of a single skeleton using explicitly registered axes."""
from . import high_order_exploration as high
from exploration_plan import mixed_radix, product_count


def page(record, skeleton_ordinal, *, resources, times, phases, start=0, limit=50):
    """Expand registered coordinates without claiming legality or verification.

    Axis keys are occurrence indexes as canonical decimal strings. Missing axes
    or an undefined cross-domain schedule leave the expansion unknown.
    """
    inputs = record['inputs']
    k = inputs['arity']
    if type(k) is not int or not 1 <= k <= 256:
        raise ValueError('Invalid occurrence count')
    operations = high.skeleton_at(inputs['kind'], inputs['operations'], k, skeleton_ordinal, inputs['maxArity'])
    if type(start) is not int or start < 0 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Invalid page')
    keys = [str(i) for i in range(k)]
    if any(not isinstance(axes, dict) or set(axes) != set(keys) for axes in (resources, times, phases)):
        return dict(status='unknown', reason='occurrence_axes_undefined', total=None, rows=[])
    resource_space = high.resource_assignments(resources)
    for key in keys:
        values = times[key]
        phase_values = phases[key]
        if (not isinstance(values, list) or not values or any(
                not isinstance(t, dict) or not isinstance(t.get('domain'), str) or not t['domain']
                or type(t.get('edge')) is not int or t['edge'] < 0 for t in values)
                or len({(t['domain'], t['edge']) for t in values}) != len(values)):
            raise ValueError('Invalid time axis')
        if (not isinstance(phase_values, list) or not phase_values or any(
                not isinstance(p, str) or not p for p in phase_values) or len(set(phase_values)) != len(phase_values)):
            raise ValueError('Invalid phase axis')
    domains = sorted({t['domain'] for key in keys for t in times[key]})
    timing = high.classify_time(domains, inputs.get('approvedSchedule', False))
    if timing['status'] != 'expandable':
        return dict(status='unknown', reason=timing['reason'], total=None, rows=[])
    if len(domains) > 1:
        schedule = inputs['approvedSchedule']
        ticks = schedule['tickByDomain']
        if any(t['edge'] not in ticks[t['domain']] and str(t['edge']) not in ticks[t['domain']]
               for key in keys for t in times[key]):
            return dict(status='unknown', reason='edge_not_in_approved_schedule', total=None, rows=[])
    high.resource_case_at(resources, 0)  # Validate resource IDs as well as axis sizes.
    identities = high.transaction_identity_count(k)
    sizes = [identities, resource_space['total']] + [len(times[key]) for key in keys] + [len(phases[key]) for key in keys]
    total = product_count(sizes)
    if start > total:
        raise ValueError('Page exceeds expansion')
    rows, identity_cache = [], {}
    for ordinal in range(start, min(total, start + limit)):
        indexes = mixed_radix(ordinal, sizes)
        if indexes[0] not in identity_cache:
            identity_cache[indexes[0]] = high.transaction_identities(k, indexes[0], 1)[0]
        identity = identity_cache[indexes[0]]
        resource = high.resource_case_at(resources, indexes[1])
        points = [times[key][indexes[2+i]] for i, key in enumerate(keys)]
        relations = [high.temporal_relation(a, b, inputs.get('approvedSchedule', False))['relation']
                     for a, b in zip(points, points[1:])]
        expected = ('same_edge', 'same_tick') if inputs['kind'] == 'simultaneous_k' else ('before',)
        valid = all(relation in expected for relation in relations)
        rows.append(dict(ordinal=str(ordinal), operations=operations, transactionIdentity=identity,
                         resources=resource, times=points,
                         phases=[phases[key][indexes[2+k+i]] for i, key in enumerate(keys)],
                         state='queued' if valid else 'structural_invalid'))
    end = start + len(rows)
    return dict(status='enumerated_coordinates_only', total=str(total), next=str(end) if end < total else None,
                scopeDigest=high.digest([record['inputDigest'], skeleton_ordinal, resources, times, phases]), rows=rows,
                evaluated=False, approved=False)
