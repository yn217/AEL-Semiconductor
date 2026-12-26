"""Explicit query construction and scalar witness replay for SEC-023."""
from formal_solver import Unsupported, type_key


def op(name, *args):
    return dict(op=name, args=list(args))


def conjunction(xs):
    return op("and", *xs) if xs else dict(op="lit", type={"kind": "bool"}, value=True)


KINDS = ("SAT", "OVERLAP", "GAP", "EFFECT_CONFLICT", "PRIORITY", "EXCLUSION",
         "IMPLICATION", "EQUIVALENCE", "BOUNDARY", "OVERFLOW", "INITIAL",
         "STATE_REACH", "TRANSITION_REACH", "SEQUENCE", "INVARIANT", "LATENCY",
         "FORBIDDEN", "ASSUMPTIONS", "VACUITY", "REPLAY")


def query(kind, terms):
    """Named terms are explicit model expressions. Missing terms are never inferred."""
    if kind not in KINDS or not isinstance(terms, dict):
        raise Unsupported("unknown obligation")
    def need(name):
        if name not in terms:
            raise Unsupported("missing term: " + name)
        return terms[name]
    if kind == "ASSUMPTIONS":
        return conjunction([])
    if kind == "GAP":
        guards = terms.get("guards")
        if not isinstance(guards, list) or not guards:
            raise Unsupported("explicit guards required")
        return conjunction([need("domain"), op("not", op("or", *guards))])
    if kind in ("OVERLAP", "EXCLUSION", "PRIORITY"):
        return conjunction([need("a"), need("b")])
    if kind == "EFFECT_CONFLICT":
        # Both values must describe the same explicitly identified target.
        if not terms.get("target"):
            raise Unsupported("shared effect target required")
        return conjunction([need("a"), need("b"), op("ne", need("effectA"), need("effectB"))])
    if kind == "IMPLICATION":
        return conjunction([need("a"), op("not", need("b"))])
    if kind == "EQUIVALENCE":
        return op("ne", need("a"), need("b"))
    if kind == "VACUITY":
        return need("antecedent")
    return need("condition")


def replay(expr, types, values):
    """Independent scalar evaluator. Missing assignments and arrays remain unknown."""
    def evaluate(e):
        name = e["op"]
        if name == "var":
            n = e["name"]
            if n not in values or values[n] is None:
                raise Unsupported("unassigned witness")
            return type_key(types[n]), values[n]
        if name == "lit":
            return type_key(e["type"]), e["value"]
        args = [evaluate(a) for a in e.get("args", [])]
        ts, vs = [a[0] for a in args], [a[1] for a in args]
        if name == "and": return ("bool",), all(vs)
        if name == "or": return ("bool",), any(vs)
        if name == "not": return ("bool",), not vs[0]
        if name == "implies": return ("bool",), not vs[0] or vs[1]
        if name == "ite": return args[1] if vs[0] else args[2]
        if name in ("eq", "ne", "lt", "le", "gt", "ge"):
            a, b = vs
            return ("bool",), {"eq": lambda: a == b, "ne": lambda: a != b, "lt": lambda: a < b,
                                "le": lambda: a <= b, "gt": lambda: a > b, "ge": lambda: a >= b}[name]()
        if name in ("extend", "truncate", "reinterpret"):
            t = type_key(e["type"])
            return t, normalize(vs[0], t)
        if name in ("add", "sub", "mul", "band", "bor", "bxor"):
            a, b = vs
            v = {"add": lambda: a+b, "sub": lambda: a-b, "mul": lambda: a*b,
                 "band": lambda: a & b, "bor": lambda: a | b, "bxor": lambda: a ^ b}[name]()
            return ts[0], normalize(v, ts[0])
        raise Unsupported("replay operation unsupported")
    def normalize(v, t):
        if t[0] != "bv":
            return v
        v %= 1 << t[1]
        return v - (1 << t[1]) if t[2] and v >= 1 << (t[1]-1) else v
    try:
        t, v = evaluate(expr)
        return "CONFIRMED" if t == ("bool",) and v is True else "MISMATCH"
    except (ValueError, KeyError, TypeError, IndexError):
        return "UNKNOWN"


def replay_trace(request, frames):
    if not isinstance(frames, list) or not frames:
        return "UNKNOWN"
    checks = []
    types = request["types"]
    for frame in frames:
        checks.extend(replay(a, types, frame) for a in request.get("assumptions", []))
    checks.append(replay(request["initial"], types, frames[0]))
    checks.append(replay(request["bad"], types, frames[-1]))
    expanded = dict(types)
    expanded.update({"next." + n: types[n] for n in request["state"]})
    for current, following in zip(frames, frames[1:]):
        values = dict(current)
        values.update({"next." + n: following.get(n) for n in request["state"]})
        checks.append(replay(request["transition"], expanded, values))
    return "MISMATCH" if "MISMATCH" in checks else "UNKNOWN" if "UNKNOWN" in checks else "CONFIRMED"
