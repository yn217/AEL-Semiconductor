"""Bounded comparison of decision-table coordinate spaces and rule revisions."""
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
                newCoordinates=difference(new, old), removedCoordinates=difference(old, new), changes=changes)
