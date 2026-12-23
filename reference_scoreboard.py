"""#433: Reference-model scoreboard matching (docs/64 §9.2, docs/51 §9.2, docs/38 §2). Candidate contract, not schema v1.

Core-only judgement. Anything the policy does not state is returned as "unknown", never guessed.
"""
import math

CLASSES = ("match", "value_mismatch", "order_violation", "extra", "duplicate", "stale_epoch", "ambiguous", "unknown")
ORIGINS = ("spec", "approved_input")


def _compare_field(rule, expected, actual):
    """Return (status, detail); status in ok / mismatch / unknown."""
    rule = rule or {}
    metric = rule.get("metric", "exact")
    special = [isinstance(v, float) and (math.isnan(v) or math.isinf(v)) for v in (expected, actual)]
    if any(special):
        policy = rule.get("specialValuePolicy")
        if policy is None:
            return "unknown", "special value without explicit specialValuePolicy"
        if policy == "nan_equal":
            same = (math.isnan(expected) and math.isnan(actual)) if all(special) and (math.isnan(expected) or math.isnan(actual)) else expected == actual
            return ("ok" if same else "mismatch"), "specialValuePolicy=nan_equal"
        if policy == "mismatch":
            return "mismatch", "specialValuePolicy=mismatch"
        return "unknown", "unrecognized specialValuePolicy"
    if metric == "exact":
        return ("ok" if expected == actual else "mismatch"), "exact"
    if metric in ("abs", "rel"):
        limit = rule.get("limit")
        if limit is None:
            return "unknown", metric + " metric without limit"
        err = abs(actual - expected)
        if metric == "abs":
            return ("ok" if err <= limit else "mismatch"), "abs err=%r limit=%r" % (err, limit)
        if expected == 0:
            zp = rule.get("zeroReferencePolicy")
            if zp == "exact":
                return ("ok" if actual == 0 else "mismatch"), "rel zero reference: exact"
            return "unknown", "rel metric with zero reference and no zeroReferencePolicy"
        rel = err / abs(expected)
        return ("ok" if rel <= limit else "mismatch"), "rel err=%r limit=%r" % (rel, limit)
    return "unknown", "unrecognized metric %r" % (metric,)


def compare_fields(policy, expected, actual):
    """Per-field comparison; returns (overall, mismatches) with overall in ok/mismatch/unknown."""
    rules = policy.get("fieldRules") or {}
    overall, out = "ok", []
    for name in sorted(set(expected) | set(actual)):
        if name not in expected or name not in actual:
            status, detail = "mismatch", "field present on one side only"
        else:
            status, detail = _compare_field(rules.get(name), expected[name], actual[name])
        if status != "ok":
            out.append(dict(field=name, status=status, detail=detail))
            if status == "unknown" and overall == "ok":
                overall = "unknown"
            if status == "mismatch":
                overall = "mismatch"
    return overall, out


class Scoreboard:
    def __init__(self, policy):
        self.policy = dict(policy)
        self.epoch = 0
        self._seq = 0
        self._pending = []
        self._done = []  # matched expected records, kept to recognise duplicates
        self.results = []

    def accept(self, key, fields, origin, time=0, source_refs=()):
        """Register an expected transaction at its accept event. Expectations must not be derived from DUT output."""
        if origin not in ORIGINS:
            raise ValueError("expected values must come from the spec or approved input, not %r" % (origin,))
        self._seq += 1
        exp = dict(key=key, epoch=self.epoch, acceptOrder=self._seq, expectedFields=dict(fields),
                   sourceRefs=list(source_refs), acceptTime=time)
        self._pending.append(exp)
        return exp

    def reset(self, time=0):
        """Advance epoch. Pending old-epoch expectations are flushed, retained, or left unknown per resetRule."""
        rule = self.policy.get("resetRule")
        self.epoch += 1
        for exp in list(self._pending):
            if exp["epoch"] == self.epoch:
                continue
            if rule == "flush":
                self._pending.remove(exp)
                self._emit("flushed", exp, None, [], dict(time=time))
            elif rule != "retain":
                exp["resetUnknown"] = True

    def _emit(self, cls, exp, actual, mismatches, evidence):
        r = dict(expectedRef=exp and (exp["key"], exp["epoch"], exp["acceptOrder"]), actualRef=actual and actual.get("ref"),
                 classification=cls, fieldMismatches=mismatches, timeEvidence=evidence)
        self.results.append(r)
        return r

    def respond(self, key, fields, epoch=None, time=0, ref=None):
        actual = dict(key=key, fields=dict(fields), ref=ref)
        epoch = self.epoch if epoch is None else epoch
        ev = dict(time=time)
        same = [e for e in self._pending if e["key"] == key and e["epoch"] == epoch]
        if not same:
            if any(d["key"] == key and d["epoch"] == epoch for d in self._done):
                return self._emit("duplicate", None, actual, [], ev)
            if epoch < self.epoch and self.policy.get("resetRule") == "flush":
                return self._emit("stale_epoch", None, actual, [], ev)
            if epoch < self.epoch and self.policy.get("resetRule") not in ("retain",):
                return self._emit("unknown", None, actual, [dict(field=None, status="unknown", detail="reset rule not stated")], ev)
            return self._emit("extra", None, actual, [], ev)
        same.sort(key=lambda e: e["acceptOrder"])
        chosen, cls = self._choose(same, fields)
        if chosen is None:
            return self._emit(cls[0], same[0], actual, cls[1], ev)
        if cls[0] == "order_violation":
            self._pending.remove(chosen)
            self._done.append(chosen)
            return self._emit("order_violation", chosen, actual, [], ev)
        overall, mism = compare_fields(self.policy, chosen["expectedFields"], fields)
        res = dict(ok="match", mismatch="value_mismatch", unknown="unknown")[overall]
        order = self._cross_id_order(chosen)
        if res == "match" and order != "ok":
            res = order
        self._pending.remove(chosen)
        self._done.append(chosen)
        return self._emit(res, chosen, actual, mism, ev)

    def _choose(self, cands, fields):
        """Pick one expected transaction without arbitrary choice. Returns (exp|None, (class, detail))."""
        rule = self.policy.get("orderingRule") or {}
        same_id = rule.get("sameId")
        if len(cands) == 1:
            return cands[0], ("ok", [])
        fits = [c for c in cands if compare_fields(self.policy, c["expectedFields"], fields)[0] == "ok"]
        if same_id == "ordered":
            if fits and fits[0] is not cands[0]:
                return fits[0], ("order_violation", [])
            return cands[0], ("ok", [])
        if same_id == "unordered":
            if len(fits) == 1:
                return fits[0], ("ok", [])
            return None, ("ambiguous", [dict(field=None, status="ambiguous", detail="%d candidates fit" % len(fits))])
        return None, ("unknown", [dict(field=None, status="unknown", detail="same-ID ordering rule not stated")])

    def _cross_id_order(self, chosen):
        earlier = [e for e in self._pending if e is not chosen and e["key"] != chosen["key"] and e["acceptOrder"] < chosen["acceptOrder"]]
        if not earlier:
            return "ok"
        cross = (self.policy.get("orderingRule") or {}).get("crossId")
        if cross == "free":
            return "ok"
        if cross == "ordered":
            return "order_violation"
        return "unknown"

    def finish(self, now, terminated=False):
        """Classify remaining expectations. Missing is confirmed only after timeout; at end without it, a candidate only."""
        timeout = (self.policy.get("timeoutRule") or {}).get("deadline")
        out = []
        for exp in self._pending:
            elapsed = timeout is not None and now - exp["acceptTime"] >= timeout
            if elapsed:
                status = "missing"
            elif terminated:
                status = "missing_candidate"
            else:
                status = "pending"
            if exp.get("resetUnknown"):
                status = "unknown" if status != "pending" else status
            out.append(dict(expectedRef=(exp["key"], exp["epoch"], exp["acceptOrder"]), status=status,
                            timeEvidence=dict(now=now, acceptTime=exp["acceptTime"], deadline=timeout)))
        return out


# Independence, staleness and cross-reference checks for manually registered reference models (docs/64 9.3).

UNKNOWN = "unknown"


def _digests(value):
    return {d for d in value if isinstance(d, str) and d} if isinstance(value, list) else set()


def assess_independence(model, rtl_digests):
    """Return the same-error risk of a reference model; never claims confirmed independence."""
    reasons = []
    shared = _digests(model.get("sharedImplementationDigests")) & _digests(rtl_digests)
    if shared:
        reasons.append("shares implementation with RTL: " + ", ".join(sorted(shared)))
    if model.get("derivedFromDut") is True:
        reasons.append("expected values derived from DUT output")
    if model.get("rtlDependencies"):
        reasons.append("depends on RTL: " + ", ".join(map(str, model["rtlDependencies"])))
    if reasons:
        return dict(status="risk", independentOracle=False, reasons=reasons)
    recorded = ("sharedImplementationDigests", "derivedFromDut", "rtlDependencies")
    missing = [k for k in recorded if k not in model]
    if missing:
        return dict(status=UNKNOWN, independentOracle=False,
                    reasons=["independence not recorded: " + ", ".join(missing)])
    return dict(status="no_recorded_dependency", independentOracle=False,
                reasons=["no dependency recorded; review still required"])


def classify_evidence(evidence, model, snapshot_id, profile_id):
    """Decide whether run evidence counts for the current model version, snapshot and profile."""
    if evidence.get("demo") or evidence.get("status") in (None, "not_run"):
        return dict(state="excluded", reason="not-run or demo evidence is not a result")
    if evidence.get("snapshotId") != snapshot_id or evidence.get("profileId") != profile_id:
        return dict(state="excluded", reason="different snapshot or profile")
    seen = evidence.get("modelVersionDigest")
    if not seen or not model.get("versionDigest"):
        return dict(state=UNKNOWN, reason="model version not recorded")
    if seen != model["versionDigest"]:
        return dict(state="stale", reason="model version changed", kept=True)
    return dict(state="current", reason="")


def select_evidence(evidence, snapshot_id, profile_id):
    """Keep only evidence recorded for exactly this snapshot and profile; never mix others."""
    if not snapshot_id or not profile_id:
        return []
    return [e for e in evidence if e.get("snapshot") == snapshot_id and e.get("profile") == profile_id]


def summarize_actuals(evidence):
    """List evidence ids that count as actual results; not-run, unrecorded and demo evidence are excluded."""
    executed = [e["id"] for e in evidence
                if not e.get("demo") and e.get("status") not in (None, "not_run")]
    return dict(executed=executed)


def cross_references(entries):
    """Link formula, monitor, scoreboard and expected/actual transactions in both directions."""
    ids = {e["id"] for e in entries}
    links, dangling = {i: set() for i in ids}, []
    for e in entries:
        for ref in e.get("refs", []):
            if ref in ids:
                links[e["id"]].add(ref)
                links[ref].add(e["id"])
            else:
                dangling.append(dict(source=e["id"], ref=ref))
    return dict(links={k: sorted(v) for k, v in links.items()}, dangling=dangling)


def runner_decision(runner):
    """Model auto-execution is deferred: only a later-phase, explicitly permitted runner may run."""
    if not isinstance(runner, dict) or runner.get("permitted") is not True:
        return dict(allowed=False, reason="no permitted runner")
    if runner.get("phase") != "later":
        return dict(allowed=False, reason="automatic execution is not in MVP scope")
    return dict(allowed=True, reason="")
