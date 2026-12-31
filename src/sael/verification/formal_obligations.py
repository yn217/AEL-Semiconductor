"""Explicit query construction and scalar witness replay for SEC-023."""
from formal_solver import Unsupported, check_expr_shape, type_key


def op(name, *args):
    return dict(op=name, args=list(args))


def conjunction(xs):
    return op("and", *xs) if xs else dict(op="lit", type={"kind": "bool"}, value=True)


KINDS = ("SAT", "OVERLAP", "GAP", "EFFECT_CONFLICT", "PRIORITY", "EXCLUSION",
         "IMPLICATION", "EQUIVALENCE", "BOUNDARY", "OVERFLOW", "INITIAL",
         "STATE_REACH", "TRANSITION_REACH", "SEQUENCE", "INVARIANT", "LATENCY",
         "FORBIDDEN", "ASSUMPTIONS", "VACUITY", "REPLAY")


def effective_guard(terms, side):
    """Apply only explicitly supplied higher-priority guards and exceptions."""
    if side not in terms:
        raise Unsupported("missing term: " + side)
    exclusions = []
    for key in (side + "HigherPriorityGuards", side + "Exceptions"):
        items = terms.get(key, [])
        if not isinstance(items, list) or any(not isinstance(x, dict) for x in items):
            raise Unsupported("invalid guard exclusions: " + key)
        exclusions.extend(items)
    return conjunction([terms[side], op("not", op("or", *exclusions))]) if exclusions else terms[side]


def precondition(kind, terms):
    if kind == "IMPLICATION":
        return effective_guard(terms, "a")
    if kind == "EFFECT_CONFLICT":
        return conjunction([effective_guard(terms, "a"), effective_guard(terms, "b")])
    return None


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
        return conjunction([effective_guard(terms, "a"), effective_guard(terms, "b")])
    if kind == "EFFECT_CONFLICT":
        # Both values must describe the same explicitly identified target.
        if not terms.get("target"):
            raise Unsupported("shared effect target required")
        if any(terms.get(k + "A") != terms.get(k + "B") for k in ("scope", "time", "target")
               if k + "A" in terms or k + "B" in terms):
            raise Unsupported("effect scope, time or target differs")
        return conjunction([effective_guard(terms, "a"), effective_guard(terms, "b"),
                            op("ne", need("effectA"), need("effectB"))])
    if kind == "IMPLICATION":
        return conjunction([effective_guard(terms, "a"), op("not", need("b"))])
    if kind == "EQUIVALENCE":
        return op("ne", need("a"), need("b"))
    if kind == "VACUITY":
        return need("antecedent")
    return need("condition")


def replay(expr, types, values):
    """Independently evaluate well-typed scalar expressions. Missing values remain unknown."""
    nodes = 0

    def scalar(t, value):
        if t[0] == "array":
            if not (isinstance(value, dict) and set(value) == {"default", "entries"}
                    and isinstance(value["entries"], list) and len(value["entries"]) <= 4096):
                raise Unsupported("invalid or unassigned array")
            default = scalar(t[2], value["default"])
            entries = {}
            for entry in value["entries"]:
                if not isinstance(entry, dict) or set(entry) != {"index", "value"}:
                    raise Unsupported("invalid array entry")
                index = scalar(t[1], entry["index"])
                if index in entries:
                    raise Unsupported("duplicate array index")
                entries[index] = scalar(t[2], entry["value"])
            return default, entries
        if t == ("bool",) and type(value) is bool:
            return value
        if t == ("int",) and type(value) is int:
            return value
        if t[0] == "bv" and type(value) is int:
            lo, hi = (-(1 << (t[1]-1)), (1 << (t[1]-1))-1) if t[2] else (0, (1 << t[1])-1)
            if lo <= value <= hi:
                return value
        if t[0] == "enum" and isinstance(value, str) and value in t[1]:
            return value
        raise Unsupported("invalid or unassigned scalar")

    def evaluate(e, depth=0):
        nonlocal nodes
        nodes += 1
        if depth > 80 or nodes > 200000 or not isinstance(e, dict):
            raise Unsupported("expression budget or shape")
        check_expr_shape(e)
        name = e["op"]
        if name == "var":
            n = e["name"]
            if n not in types or n not in values:
                raise Unsupported("unassigned witness")
            t = type_key(types[n])
            return t, scalar(t, values[n])
        if name == "lit":
            t = type_key(e["type"])
            return t, scalar(t, e["value"])
        args = [evaluate(a, depth+1) for a in e.get("args", [])]
        ts, vs = [a[0] for a in args], [a[1] for a in args]
        boolean = ("bool",)
        if name in ("and", "or") and ts and all(t == boolean for t in ts):
            return boolean, all(vs) if name == "and" else any(vs)
        if name == "not" and ts == [boolean]:
            return boolean, not vs[0]
        if name == "implies" and ts == [boolean, boolean]:
            return boolean, not vs[0] or vs[1]
        if name == "ite" and len(ts) == 3 and ts[0] == boolean and ts[1] == ts[2]:
            return args[1] if vs[0] else args[2]
        if name == "select" and len(ts) == 2 and ts[0][0] == "array" and ts[0][1] == ts[1]:
            default, entries = vs[0]
            return ts[0][2], entries.get(vs[1], default)
        if name == "store" and len(ts) == 3 and ts[0][0] == "array" and ts[0][1:] == tuple(ts[1:]):
            default, entries = vs[0]
            return ts[0], (default, {**entries, vs[1]: vs[2]})
        if name in ("eq", "ne") and len(ts) == 2 and ts[0] == ts[1] and ts[0][0] == "array":
            (a, left), (b, right) = vs
            indices = set(left) | set(right)
            equal = all(left.get(i, a) == right.get(i, b) for i in indices)
            if a != b and not (ts[0][1][0] == "bv" and len(indices) == 1 << ts[0][1][1]):
                equal = False
            return boolean, equal if name == "eq" else not equal
        if (name in ("eq", "ne", "lt", "le", "gt", "ge") and len(ts) == 2
                and ts[0] == ts[1] and ts[0][0] != "array"
                and (name in ("eq", "ne") or ts[0][0] in ("int", "bv"))):
            a, b = vs
            return ("bool",), {"eq": lambda: a == b, "ne": lambda: a != b, "lt": lambda: a < b,
                                "le": lambda: a <= b, "gt": lambda: a > b, "ge": lambda: a >= b}[name]()
        if name in ("extend", "truncate", "reinterpret") and len(ts) == 1 and ts[0][0] == "bv":
            t = type_key(e["type"])
            old = ts[0]
            valid = (t[0] == "bv" and
                     ((name == "reinterpret" and t[1] == old[1]) or
                      (name == "extend" and t[1] > old[1] and t[2] == old[2]) or
                      (name == "truncate" and t[1] < old[1] and t[2] == old[2])))
            if valid:
                return t, normalize(vs[0], t)
        if (name in ("add", "sub", "mul", "band", "bor", "bxor") and len(ts) == 2
                and ts[0] == ts[1] and ts[0][0] in ("int", "bv")
                and (name in ("add", "sub", "mul") or ts[0][0] == "bv")):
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
