"""Condition splitting for docs/90 §8.5. Results are candidates, never verified facts."""
import itertools

MAX_CELLS = 100000
UNDEFINED = "undefined_candidate"


def bool_split():
    return [dict(value=False, kind="false"), dict(value=True, kind="true"),
            dict(value=None, kind="unknown")]


def integer_split(k, lower, upper):
    if not all(type(x) is int for x in (k, lower, upper)) or lower > upper:
        raise ValueError("Invalid integer domain")
    points = [v for v in (k - 1, k, k + 1) if lower <= v <= upper]
    ranges = []
    if lower <= k - 1:
        ranges.append(dict(kind="below", lower=lower, upper=min(k - 1, upper)))
    if lower <= k <= upper:
        ranges.append(dict(kind="at", lower=k, upper=k))
    if k + 1 <= upper:
        ranges.append(dict(kind="above", lower=max(k + 1, lower), upper=upper))
    return dict(points=points, ranges=ranges, kContained=lower <= k <= upper)


def enum_split(values):
    if not isinstance(values, list) or not values or len(set(values)) != len(values):
        raise ValueError("Enum values must be a non-empty unique list")
    return [dict(value=v) for v in values]


def cross_check(axes, rules):
    """axes: {name: [atoms]}; rules: {id: {axis: set(atoms)}} (missing axis = any)."""
    names = sorted(axes)
    size = 1
    for n in names:
        size *= len(axes[n])
    if size > MAX_CELLS:
        return dict(status="limit", exhaustive="unknown", exclusive="unknown", holes=[], overlaps=[])
    holes, overlaps = [], []
    for combo in itertools.product(*(axes[n] for n in names)):
        cell = dict(zip(names, combo))
        hit = [rid for rid, r in sorted(rules.items())
               if all(a not in r or cell[a] in r[a] for a in names)]
        if not hit:
            holes.append(cell)
        elif len(hit) > 1:
            overlaps.append(dict(cell=cell, rules=hit))
    return dict(status="checked", exhaustive=not holes, exclusive=not overlaps,
                holes=holes, overlaps=overlaps)


def apply_updates(pre, updates, resolution=None):
    """All updates read the same pre. Differing writes to one target stay undefined
    unless resolution[target] names a winning update id."""
    resolution = resolution or {}
    by_target = {}
    for u in updates:
        by_target.setdefault(u["target"], []).append(u)
    post, conflicts = dict(pre), []
    for target, items in sorted(by_target.items()):
        values = {u["id"]: u["expr"](dict(pre)) for u in items}
        if len(set(map(repr, values.values()))) == 1:
            post[target] = next(iter(values.values()))
            continue
        winner = resolution.get(target)
        if winner in values:
            post[target] = values[winner]
        else:
            post[target] = UNDEFINED
            conflicts.append(dict(target=target, writers=sorted(values), status=UNDEFINED))
    return dict(post=post, conflicts=conflicts)


def sample_at(series, domain, point, want_domain):
    """No cross-domain interpolation: other domain or missing sample -> unknown."""
    if domain != want_domain or point not in series:
        return dict(status="unknown", value=None)
    return dict(status="known", value=series[point])
