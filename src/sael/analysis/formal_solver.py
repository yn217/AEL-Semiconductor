"""Typed, allowlisted local SMT queries. No source text is evaluated as code."""
import hashlib
import json
import multiprocessing
import time

from sael.analysis.formal_control import check_formal_cancel


class Unsupported(ValueError):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def type_key(t):
    if not isinstance(t, dict):
        raise Unsupported("explicit type required")
    k = t.get("kind")
    if k in ("bool", "int") and set(t) == {"kind"}:
        return (k,)
    if k == "bv" and set(t) == {"kind", "width", "signed"} and type(t["width"]) is int and 1 <= t["width"] <= 4096 and type(t["signed"]) is bool:
        return (k, t["width"], t["signed"])
    if k == "enum" and set(t) == {"kind", "values"}:
        v = t["values"]
        if isinstance(v, list) and v and len(v) <= 256 and all(isinstance(x, str) and x for x in v) and len(set(v)) == len(v):
            return (k, tuple(v))
    if k == "array" and set(t) == {"kind", "index", "value"}:
        i, v = type_key(t["index"]), type_key(t["value"])
        if i[0] in ("int", "bv") and v[0] in ("bool", "int", "bv"):
            return (k, i, v)
    raise Unsupported("unsupported type or type attributes")


BOOL = ("bool",)
MAX_BATCH_QUERIES = 128


def check_expr_shape(e):
    """Reject ignored fields and malformed argument containers before compilation or replay."""
    if not isinstance(e, dict) or not isinstance(e.get('op'), str):
        raise Unsupported('invalid expression shape')
    name = e['op']
    required = ({'op', 'name'} if name == 'var' else {'op', 'type', 'value'} if name == 'lit'
                else {'op', 'type', 'args'} if name in ('extend', 'truncate', 'reinterpret') else {'op', 'args'})
    if set(e) != required or ('args' in e and not isinstance(e['args'], list)):
        raise Unsupported('invalid expression fields')


class Compiler:
    def __init__(self, declarations):
        import z3
        self.z = z3
        self.types = {n: type_key(t) for n, t in declarations.items()}
        if any(not isinstance(n, str) or not n or len(n) > 160 for n in self.types):
            raise Unsupported("invalid symbol")
        self.sorts = {}
        self.nodes = 0

    def sort(self, t):
        z = self.z
        if t[0] == "bool":
            return z.BoolSort()
        if t[0] == "int":
            return z.IntSort()
        if t[0] == "bv":
            return z.BitVecSort(t[1])
        if t[0] == "array":
            return z.ArraySort(self.sort(t[1]), self.sort(t[2]))
        if t not in self.sorts:
            name = "E_" + digest(t)[:20]
            self.sorts[t] = z.EnumSort(name, [name + "_" + str(i) for i in range(len(t[1]))])
        return self.sorts[t][0]

    def literal(self, t, v):
        z = self.z
        if t == BOOL and type(v) is bool:
            return z.BoolVal(v)
        if t[0] == "int" and type(v) is int:
            return z.IntVal(v)
        if t[0] == "bv" and type(v) is int:
            lo, hi = (-(1 << (t[1]-1)), (1 << (t[1]-1))-1) if t[2] else (0, (1 << t[1])-1)
            if lo <= v <= hi:
                return z.BitVecVal(v, t[1])
        if t[0] == "enum" and v in t[1]:
            self.sort(t)
            return self.sorts[t][1][t[1].index(v)]
        raise Unsupported("literal does not match its explicit type")

    def expr(self, e, env, depth=0):
        self.nodes += 1
        if self.nodes > 200000 or depth > 80 or not isinstance(e, dict):
            raise Unsupported("expression budget or shape")
        check_expr_shape(e)
        op = e.get("op")
        if op == "var":
            if e.get("name") not in env:
                raise Unsupported("undeclared symbol")
            return self.types[e["name"]], env[e["name"]]
        if op == "lit":
            t = type_key(e.get("type"))
            return t, self.literal(t, e.get("value"))
        args = [self.expr(a, env, depth+1) for a in e.get("args", [])]
        ts, vs = [a[0] for a in args], [a[1] for a in args]
        z = self.z
        if op in ("and", "or") and args and all(t == BOOL for t in ts):
            return BOOL, (z.And(*vs) if op == "and" else z.Or(*vs))
        if op == "not" and ts == [BOOL]:
            return BOOL, z.Not(vs[0])
        if op == "implies" and ts == [BOOL, BOOL]:
            return BOOL, z.Implies(*vs)
        if op == "ite" and len(ts) == 3 and ts[0] == BOOL and ts[1] == ts[2]:
            return ts[1], z.If(*vs)
        if len(ts) == 2 and ts[0] == ts[1]:
            t, (a, b) = ts[0], vs
            if op in ("eq", "ne"):
                return BOOL, a == b if op == "eq" else a != b
            if t[0] in ("int", "bv"):
                if op in ("lt", "le", "gt", "ge"):
                    if t[0] == "bv" and not t[2]:
                        return BOOL, {"lt": z.ULT, "le": z.ULE, "gt": z.UGT, "ge": z.UGE}[op](a, b)
                    return BOOL, {"lt": lambda: a < b, "le": lambda: a <= b, "gt": lambda: a > b, "ge": lambda: a >= b}[op]()
                if op in ("add", "sub", "mul"):
                    return t, {"add": lambda: a+b, "sub": lambda: a-b, "mul": lambda: a*b}[op]()
                if t[0] == "bv" and op in ("band", "bor", "bxor"):
                    return t, {"band": lambda: a & b, "bor": lambda: a | b, "bxor": lambda: a ^ b}[op]()
        if op == "select" and len(ts) == 2 and ts[0][0] == "array" and ts[0][1] == ts[1]:
            return ts[0][2], z.Select(*vs)
        if op == "store" and len(ts) == 3 and ts[0][0] == "array" and ts[0][1:] == tuple(ts[1:]):
            return ts[0], z.Store(*vs)
        if op in ("extend", "truncate", "reinterpret") and len(ts) == 1 and ts[0][0] == "bv":
            target = type_key(e.get("type"))
            if target[0] == "bv":
                old, new = ts[0][1], target[1]
                if op == "reinterpret" and old == new:
                    return target, vs[0]
                if op == "extend" and new > old and target[2] == ts[0][2]:
                    return target, (z.SignExt if ts[0][2] else z.ZeroExt)(new-old, vs[0])
                if op == "truncate" and new < old and target[2] == ts[0][2]:
                    return target, z.Extract(new-1, 0, vs[0])
        raise Unsupported("unsupported operation or mismatched types: " + str(op))

    def boolean(self, e, env):
        t, v = self.expr(e, env)
        if t != BOOL:
            raise Unsupported("Boolean expression required")
        return v

    def env(self, suffix=""):
        return {n: self.z.Const(n + suffix, self.sort(t)) for n, t in self.types.items()}

    def values(self, model, env, completed=None):
        """Export scalar model values, completing unconstrained scalars when needed.

        Completion supplies a valid arbitrary assignment in the solver model.
        Arrays are exported only as a constant default and finite stores.
        Other solver array representations remain unknown.
        """
        z = self.z
        out = {}
        def scalar(t, x):
            if z.is_true(x) or z.is_false(x):
                return z.is_true(x)
            if z.is_int_value(x):
                return x.as_long()
            if z.is_bv_value(x):
                a = x.as_long()
                return a - (1 << t[1]) if t[2] and a >= 1 << (t[1]-1) else a
            if t[0] == "enum" and str(x) in [str(q) for q in self.sorts[t][1]]:
                return t[1][[str(q) for q in self.sorts[t][1]].index(str(x))]
            return None

        def array(t, x):
            entries = {}
            stores = 0
            while z.is_store(x) and stores < 4096:
                stores += 1
                index = scalar(t[1], x.arg(1))
                value = scalar(t[2], x.arg(2))
                if index is None or value is None:
                    return None
                entries.setdefault(index, value)  # outermost store wins
                x = x.arg(0)
            if not z.is_const_array(x):
                return None
            default = scalar(t[2], x.arg(0))
            if default is None:
                return None
            return dict(default=default, entries=[dict(index=i, value=entries[i]) for i in sorted(entries)])

        for n, v in env.items():
            t = self.types[n]
            x = model.eval(v, model_completion=False)
            if t[0] in ('bool', 'int', 'bv', 'enum', 'array') and z.eq(x, v):
                x = model.eval(v, model_completion=True)
                if completed is not None:
                    completed.append(n)
            out[n] = array(t, x) if t[0] == 'array' else scalar(t, x)
        return out


def _solve(request):
    """Check the assumption region before interpreting a query result."""
    import z3
    assumptions = request.get('assumptions', [])
    if not assumptions:
        return dict(_solve_query(request), assumptionStatus='consistent')
    started = time.monotonic()
    timeout = request.get('timeoutMs', 1000)
    deadline = started + timeout / 1000
    compiler = Compiler(request['types'])
    env = compiler.env()
    solver = z3.Solver()
    solver.set(timeout=timeout, random_seed=0)
    if request.get('resourceLimit') is not None:
        solver.set(rlimit=request['resourceLimit'])
    for assumption in assumptions:
        solver.add(compiler.boolean(assumption, env))
    remaining_ms = int((deadline - time.monotonic()) * 1000)
    if remaining_ms <= 0:
        return dict(result='TIMEOUT', assumptionStatus='unknown', reason='assumption deadline',
                    inputDigest=digest(request), solver=z3.get_version_string())
    solver.set(timeout=remaining_ms)
    result = solver.check()
    if result != z3.sat:
        if result == z3.unsat:
            return dict(result='BLOCKED', assumptionStatus='inconsistent', reason='contradictory assumptions',
                        inputDigest=digest(request), solver=z3.get_version_string())
        reason = solver.reason_unknown()
        return dict(result='TIMEOUT' if 'timeout' in reason else 'UNKNOWN', assumptionStatus='unknown',
                    reason=reason, inputDigest=digest(request), solver=z3.get_version_string())
    return dict(_solve_query(request, deadline=deadline, started_at=started), assumptionStatus='consistent')


def _solve_query(request, deadline=None, started_at=None):
    import z3
    c = Compiler(request["types"])
    s = z3.Solver()
    s.set(timeout=request.get("timeoutMs", 1000), random_seed=0)
    if request.get("resourceLimit") is not None:
        s.set(rlimit=request["resourceLimit"])
    env = c.env()
    kind = request["kind"]
    if kind != "bmc":
        for a in request.get("assumptions", []):
            s.add(c.boolean(a, env))
    bound = request.get("bound")
    if kind == "bmc":
        if type(bound) is not int or not 0 <= bound <= 64:
            raise Unsupported("bound must be 0..64")
        check_scope = request.get("checkScope", "ALL_PREFIXES")
        if check_scope not in ("ALL_PREFIXES", "FINAL"):
            raise Unsupported("invalid BMC check scope")
        names = request.get("state", [])
        if not names or len(set(names)) != len(names) or any(n not in c.types for n in names):
            raise Unsupported("explicit state symbols required")
        frames = [c.env("@"+str(i)) for i in range(bound+1)]
        for a in request.get("assumptions", []):
            s.add(c.boolean(a, frames[0]))
        s.add(c.boolean(request["initial"], frames[0]))
        # Check each prefix separately so a dead end cannot hide a shorter witness.
        started = started_at if started_at is not None else time.monotonic()
        deadline = deadline if deadline is not None else started + request.get('timeoutMs', 1000) / 1000
        queries = []
        artifact_bytes = 0
        for i in range(bound+1):
            remaining_ms = int((deadline - time.monotonic()) * 1000)
            if remaining_ms <= 0:
                return dict(result='TIMEOUT', reason='bounded query deadline', exploredThrough=i-1,
                            inputDigest=digest(request))
            s.set(timeout=remaining_ms)
            feasible = s.check()
            if feasible != z3.sat:
                if feasible != z3.unsat:
                    return dict(result="TIMEOUT" if "timeout" in s.reason_unknown() else "UNKNOWN",
                                reason=s.reason_unknown(), exploredThrough=i-1)
                return dict(result="BLOCKED" if i == 0 or check_scope == "FINAL" else "UNSAT", bound=bound, checkScope=check_scope,
                            reason="initial frontier unsatisfiable" if i == 0 else "reachable frontier ends",
                            firstUnreachableDepth=i, exploredThrough=i-1, solver=z3.get_version_string(),
                            inputDigest=digest(request), smtlib=s.sexpr(), smtQueries=queries,
                            frontierCheck=dict(depth=i, result='UNSAT', smtlib=s.sexpr(),
                                               digest=hashlib.sha256(s.sexpr().encode('utf-8')).hexdigest()))
            if check_scope == "ALL_PREFIXES" or i == bound:
                s.push()
                s.add(c.boolean(request["bad"], frames[i]))
                smt = s.sexpr()
                artifact_bytes += len(smt.encode("utf-8"))
                if artifact_bytes > 8 * 1024 * 1024:
                    raise Unsupported("bounded query artifact budget exceeded")
                r = s.check()
                queries.append(dict(depth=i, result=str(r).upper(), smtlib=smt,
                                    digest=hashlib.sha256(smt.encode("utf-8")).hexdigest()))
                if r == z3.sat:
                    m = s.model()
                    witness, completed = [], []
                    for time_index, frame in enumerate(frames[:i+1]):
                        names_completed = []
                        witness.append(c.values(m, frame, names_completed))
                        completed.extend(dict(time=time_index, symbol=n) for n in names_completed)
                    return dict(result="SAT", depth=i, checkScope=check_scope, witness=witness, modelCompletion=completed,
                                witnessComplete=all(v is not None for frame in witness for v in frame.values()),
                                solver=z3.get_version_string(), inputDigest=digest(request), smtlib=s.sexpr(),
                                smtQueries=queries, elapsedMs=int((time.monotonic()-started)*1000))
                # Z3 may clear the last check's reason after pop().
                reason = s.reason_unknown() if r != z3.unsat else None
                s.pop()
                if r != z3.unsat:
                    return dict(result="TIMEOUT" if "timeout" in reason else "UNKNOWN", reason=reason,
                                exploredThrough=i-1, unresolvedDepth=i, inputDigest=digest(request))
            if i < bound:
                # next names refer to the following frame; other names use the current frame.
                transition_env = dict(frames[i])
                types_before = dict(c.types)
                try:
                    for n in names:
                        nn = "next." + n
                        if nn in c.types:
                            raise Unsupported("next namespace collision")
                        c.types[nn] = c.types[n]
                        transition_env[nn] = frames[i+1][n]
                    s.add(c.boolean(request["transition"], transition_env))
                finally:
                    c.types = types_before
                for a in request.get("assumptions", []):
                    s.add(c.boolean(a, frames[i+1]))
        return dict(result="UNSAT", bound=bound, checkScope=check_scope, solver=z3.get_version_string(),
                    inputDigest=digest(request), smtlib=queries[-1]["smtlib"], smtQueries=queries,
                    elapsedMs=int((time.monotonic()-started)*1000))
    s.add(c.boolean(request["query"], env))
    started = started_at if started_at is not None else time.monotonic()
    if deadline is not None:
        remaining_ms = int((deadline - time.monotonic()) * 1000)
        if remaining_ms <= 0:
            return dict(result='TIMEOUT', reason='query deadline', inputDigest=digest(request))
        s.set(timeout=remaining_ms)
    r = s.check()
    out = dict(result=str(r).upper(), solver=z3.get_version_string(),
               elapsedMs=int((time.monotonic()-started)*1000), inputDigest=digest(request),
               smtlib=s.sexpr())
    if r == z3.sat:
        completed = []
        out["witness"] = c.values(s.model(), env, completed)
        out["modelCompletion"] = completed
        out["witnessComplete"] = all(v is not None for v in out["witness"].values())
    elif r == z3.unknown:
        out.update(result="TIMEOUT" if "timeout" in s.reason_unknown() else "UNKNOWN", reason=s.reason_unknown())
    return out


def _worker(pipe, request):
    try:
        kind = request.get("kind")
        pipe.send(_diagnose(request) if kind == "diagnose" else _solve_many(request) if kind == "batch" else _solve(request))
    except (Unsupported, KeyError, TypeError, ValueError, ImportError) as e:
        pipe.send(dict(result="BLOCKED", reason=str(e)))
    except Exception as e:
        pipe.send(dict(result="ERROR", reason=str(e)))
    finally:
        pipe.close()


def _diagnose(request):
    import z3
    started = time.monotonic()
    deadline = started + request.get('timeoutMs', 1000) / 1000
    c = Compiler(request["types"])
    env = c.env()
    assumptions = request.get("assumptions", [])
    if len(assumptions) > 16:
        raise Unsupported("sensitivity limit is 16 assumptions")
    expressions = [c.boolean(a, env) for a in assumptions]
    q = c.boolean(request["query"], env)
    s = z3.Solver()
    s.set(random_seed=0)
    if request.get('resourceLimit') is not None:
        s.set(rlimit=request['resourceLimit'])

    def check(*tags):
        remaining = int((deadline - time.monotonic()) * 1000)
        if remaining <= 0:
            return 'TIMEOUT'
        s.set(timeout=remaining)
        result = s.check(*tags)
        if result == z3.unknown:
            return 'TIMEOUT' if 'timeout' in s.reason_unknown() else 'UNKNOWN'
        return str(result).upper()

    tags = [z3.FreshBool("assumption") for _ in expressions]
    for tag, expr in zip(tags, expressions):
        s.add(z3.Implies(tag, expr))
    # Diagnose the background independently of the query. An inconsistent
    # background can still have a useful core and leave-one-out diagnostics.
    background = check(*tags)
    status = {'SAT': 'consistent', 'UNSAT': 'inconsistent'}.get(background, 'unknown')
    if status == 'unknown':
        return dict(result=background, assumptionStatus=status, coreIndices=[], sensitivity=[],
                    coreIsMinimal=False, solver=z3.get_version_string(), inputDigest=digest(request))
    s.push()
    s.add(q)
    result = check(*tags)
    core = {str(x) for x in s.unsat_core()} if result == 'UNSAT' else set()
    sensitivity = []
    for i in range(len(tags)):
        sensitivity.append(check(*(t for j, t in enumerate(tags) if i != j)))
    s.pop()
    return dict(result=result, assumptionStatus=status, coreIndices=[i for i, t in enumerate(tags) if str(t) in core],
                coreIsMinimal=False, sensitivity=sensitivity, solver=z3.get_version_string(),
                inputDigest=digest(request))


def _solve_many(request):
    """Incremental static checks sharing a typed context and background constraints."""
    import z3
    c = Compiler(request["types"])
    env = c.env()
    s = z3.Solver()
    s.set(timeout=request.get("timeoutMs", 1000), random_seed=0)
    if request.get('resourceLimit') is not None:
        s.set(rlimit=request['resourceLimit'])
    assumptions = request.get("assumptions", [])
    for a in assumptions:
        s.add(c.boolean(a, env))
    if assumptions:
        feasible = s.check()
        if feasible != z3.sat:
            status = 'inconsistent' if feasible == z3.unsat else 'unknown'
            reason = 'contradictory assumptions' if feasible == z3.unsat else s.reason_unknown()
            result = 'BLOCKED' if feasible == z3.unsat else 'TIMEOUT' if 'timeout' in reason else 'UNKNOWN'
            return dict(result='BATCH', items=[dict(result=result, assumptionStatus=status, reason=reason,
                                                    solver=z3.get_version_string(),
                                                    inputDigest=digest([request['types'], assumptions, q,
                                                                        request.get('timeoutMs', 1000),
                                                                        z3.get_version_string()]))
                                               for q in request['queries']])
    out = []
    for q in request["queries"]:
        s.push()
        try:
            s.add(c.boolean(q, env))
            start = time.perf_counter()
            r = s.check()
            result = dict(result=str(r).upper(), solver=z3.get_version_string(),
                          assumptionStatus='consistent',
                          elapsedMs=round((time.perf_counter()-start)*1000, 3), smtlib=s.sexpr(),
                          inputDigest=digest([request["types"], request.get("assumptions", []),
                                              q, request.get("timeoutMs", 1000), request.get("resourceLimit"), z3.get_version_string()]))
            if r == z3.sat:
                completed = []
                result["witness"] = c.values(s.model(), env, completed)
                result["modelCompletion"] = completed
                result["witnessComplete"] = all(v is not None for v in result["witness"].values())
            elif r == z3.unknown:
                result.update(result="TIMEOUT" if "timeout" in s.reason_unknown() else "UNKNOWN",
                              reason=s.reason_unknown())
            out.append(result)
        except (Unsupported, KeyError, TypeError, ValueError) as e:
            out.append(dict(result="BLOCKED", reason=str(e)))
        finally:
            s.pop()
    return dict(result="BATCH", items=out)


def solve(request):
    """Isolated execution with a hard wall deadline. Missing solver is explicitly blocked."""
    if not isinstance(request, dict):
        return dict(result="BLOCKED", reason="request must be an object")
    if request.get("kind") == "batch":
        queries = request.get("queries")
        if not isinstance(queries, list) or not 1 <= len(queries) <= MAX_BATCH_QUERIES:
            return dict(result="BLOCKED", reason=f"batch requires 1..{MAX_BATCH_QUERIES} queries")
    timeout = request.get("timeoutMs", 1000)
    if type(timeout) is not int or not 1 <= timeout <= 30000:
        return dict(result="BLOCKED", reason="timeoutMs must be 1..30000")
    limit = request.get("resourceLimit")
    if limit is not None and (type(limit) is not int or not 1 <= limit <= 2**31-1):
        return dict(result="BLOCKED", reason="resourceLimit must be 1..2147483647")
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe(duplex=False)
    p = ctx.Process(target=_worker, args=(child, request), daemon=True)
    p.start()
    child.close()
    try:
        multiplier = len(request.get("queries", [])) + 1 if request.get("kind") == "batch" else 18 if request.get("kind") == "diagnose" else 1
        deadline = time.monotonic() + timeout / 1000 * multiplier + 3
        while True:
            check_formal_cancel()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return dict(result="TIMEOUT", reason="worker deadline")
            if parent.poll(min(remaining, 0.05)):
                check_formal_cancel()
                try:
                    return parent.recv()
                except EOFError:
                    return dict(result="ERROR", reason="solver process exited")
    finally:
        parent.close()
        if p.is_alive():
            p.terminate()
        p.join()
