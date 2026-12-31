"""Bounded comparison of decision-table coordinate spaces and rule revisions."""
from itertools import product
from math import prod
import json


def domains(table):
    return {a['id']: [p['id'] for p in a['partitions']] for a in sorted(table['axes'], key=lambda a: a['id'])}


def difference(left, right, limit=20):
    """Count coordinates in left absent from right; skip shared Cartesian blocks."""
    axes = list(left)
    sizes = [len(left[a]) for a in axes]
    total = prod(sizes)
    same_axes = set(left) == set(right)
    sets = {a: set(values) for a, values in right.items()}
    shared = prod(len(set(left[a]) & sets[a]) for a in axes) if same_axes else 0
    count = total - shared
    suffix_size = [1] * (len(axes) + 1)
    suffix_shared = [True] * (len(axes) + 1)
    for i in range(len(axes) - 1, -1, -1):
        suffix_size[i] = sizes[i] * suffix_size[i + 1]
        suffix_shared[i] = same_axes and suffix_shared[i + 1] and set(left[axes[i]]) <= sets[axes[i]]
    rows, cursor = [], 0
    while cursor < total and len(rows) < limit and count:
        skip = 0
        for i, axis in enumerate(axes) if same_axes else ():
            value = left[axis][(cursor // suffix_size[i + 1]) % sizes[i]]
            if value not in sets[axis]:
                break
            if suffix_shared[i + 1]:
                skip = suffix_size[i + 1]
                break
        if skip:
            cursor = (cursor // skip + 1) * skip
        else:
            selection = {axis: left[axis][(cursor // suffix_size[i + 1]) % sizes[i]]
                         for i, axis in enumerate(axes)}
            rows.append(selection)
            cursor += 1
    return dict(count=str(count), examples=rows, truncated=count > len(rows))


def changed_cell_examples(before, after, limit=20, scan_limit=1000):
    """Compare candidate cells on shared coordinates touched by changed rules.

    Only candidate content is compared. Review decisions are handled separately.
    The scan is bounded even when a wildcard rule spans a large product.
    """
    from decision_table import DecisionTablePreview

    old_domain, new_domain = domains(before), domains(after)
    if old_domain.keys() != new_domain.keys():
        return dict(examples=[], scanned=0, complete=True)
    new_sets = {axis: set(values) for axis, values in new_domain.items()}
    shared = {axis: [v for v in values if v in new_sets[axis]]
              for axis, values in old_domain.items()}
    if any(not values for values in shared.values()):
        return dict(examples=[], scanned=0, complete=True)
    old_rules = {r['id']: r for r in before['rules']}
    new_rules = {r['id']: r for r in after['rules']}
    changed = sorted(k for k in old_rules.keys() | new_rules.keys() if old_rules.get(k) != new_rules.get(k))
    old_preview, new_preview = DecisionTablePreview(before), DecisionTablePreview(after)
    seen, examples, visits = set(), [], 0
    axes = list(shared)

    def cells(preview, selection):
        row = preview._row(selection, preview._matches(selection), '')
        return {c['outputId']: [dict(candidate, priority=preview.rules[candidate['ruleId']].get('priority'),
                                     priorityAnchorRefs=preview.rules[candidate['ruleId']].get('priorityAnchorRefs', []))
                                for candidate in c['candidateBasis']] for c in row['cells']}

    selectors = [rule['selector'] for key in changed for rule in (old_rules.get(key), new_rules.get(key))
                 if rule is not None]
    # Adding or removing an output changes the cell set even if no rule was
    # edited. Inspect the shared domain under the same bounded scan budget.
    if {o['id'] for o in before['outputs']} != {o['id'] for o in after['outputs']}:
        selectors.insert(0, {})
    for selector in selectors:
        values = [([v for v in shared[a] if v in selector[a]]
                   if a in selector else shared[a]) for a in axes]
        for coordinate in product(*values):
            visits += 1
            if visits > scan_limit:
                return dict(examples=examples, scanned=len(seen), complete=False)
            if coordinate in seen:
                continue
            if len(seen) >= scan_limit or len(examples) >= limit:
                return dict(examples=examples, scanned=len(seen), complete=False)
            seen.add(coordinate)
            selection = dict(zip(axes, coordinate))
            old_cells, new_cells = cells(old_preview, selection), cells(new_preview, selection)
            outputs = [dict(outputId=o, before=old_cells.get(o, [])[:5], after=new_cells.get(o, [])[:5],
                            beforeCount=len(old_cells.get(o, [])), afterCount=len(new_cells.get(o, [])))
                       for o in sorted(old_cells.keys() | new_cells.keys())
                       if o not in old_cells or o not in new_cells or old_cells[o] != new_cells[o]]
            if outputs:
                examples.append(dict(selections=selection, outputs=outputs[:20], outputCount=len(outputs)))
    return dict(examples=examples, scanned=len(seen), complete=True)


def compare(before, after):
    old, new = domains(before), domains(after)
    changes = {}
    for field in ('axes', 'outputs', 'rules'):
        a = {item['id']: item for item in before[field]}
        b = {item['id']: item for item in after[field]}
        groups = dict(added=sorted(b.keys() - a.keys()), removed=sorted(a.keys() - b.keys()),
                      changed=sorted(k for k in a.keys() & b.keys() if a[k] != b[k]))
        changes[field] = {k: dict(count=len(v), ids=v[:100]) for k, v in groups.items()}
        details = []
        for key in groups['changed'][:20]:
            fields = {name: dict(before=a[key].get(name), after=b[key].get(name))
                      for name in a[key].keys() | b[key].keys() if a[key].get(name) != b[key].get(name)}
            detail = dict(id=key, fields=fields)
            details.append(detail if len(json.dumps(detail, ensure_ascii=False).encode()) <= 8192
                           else dict(id=key, omitted=True))
        changes[field]['details'] = details
    return dict(titleChange=None if before['title'] == after['title'] else
                dict(before=before['title'], after=after['title']),
                newCoordinates=difference(new, old), removedCoordinates=difference(old, new), changes=changes,
                changedCells=changed_cell_examples(before, after))


def overlapping_approval_impact(before, after, approved, max_checks=100000):
    """Find unchanged approved rules that overlap a changed rule on an output.

    Compare selector intersections symbolically. If the work budget is reached,
    remaining approvals are conservatively marked for review, never certified safe.
    """
    old = {r['id']: r for r in before['rules']}
    new = {r['id']: r for r in after['rules']}
    changed = {key for key in old.keys() | new.keys() if old.get(key) != new.get(key)}
    domains_by_version = [domains(before), domains(after)]
    affected, checks = set(), 0
    for version, rules in enumerate((old, new)):
        domain = {axis: set(values) for axis, values in domains_by_version[version].items()}
        by_output = {}
        for key in changed:
            if key in rules:
                for output in rules[key]['expectations']:
                    by_output.setdefault(output, set()).add(key)
        for key in approved:
            if key in affected or key not in rules or key in changed:
                continue
            rule = rules[key]
            competitors = set().union(*(by_output.get(o, set()) for o in rule['expectations']))
            for other_id in sorted(competitors):
                if checks >= max_checks:
                    return dict(ruleIds=sorted(set(approved) - changed), complete=False)
                checks += 1
                other = rules[other_id]
                if all(domain[axis] & set(rule['selector'].get(axis, domain[axis])) &
                       set(other['selector'].get(axis, domain[axis])) for axis in domain):
                    affected.add(key)
                    break
    return dict(ruleIds=sorted(affected), complete=True)
