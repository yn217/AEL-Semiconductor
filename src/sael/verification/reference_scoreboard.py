"""#433: Reference-model scoreboard matching (docs/64 §9.2, docs/51 §9.2, docs/38 §2). Candidate contract, not schema v1.

Core-only judgement. Anything the policy does not state is returned as "unknown", never guessed.
"""
import math
import struct

CLASSES = ("match", "value_mismatch", "order_violation", "extra", "duplicate", "stale_epoch", "ambiguous", "unknown")
ORIGINS = ("spec", "approved_input")
IDENTITY_SCOPES = ("per-id",)
MATCHING_RULES = ("key+epoch",)
CHAIN_KINDS = ("requirement", "acceptance", "obligation", "pattern", "checkpoint")


def _ordered(x):
    """Map a float64 to an integer so that adjacent representable values differ by 1."""
    bits = struct.unpack(">q", struct.pack(">d", x))[0]
    return bits if bits >= 0 else -(bits & 0x7FFFFFFFFFFFFFFF)


def check_error_budget(budget, observed):
    """docs/38 ErrorBudget {metric,limit,domain,zeroReferencePolicy} plus the required statistic (max or mean).

    observed maps statistic name to the measured error. A mean never satisfies a max requirement.
    """
    stat = budget.get("statistic")
    if stat not in ("max", "mean") or budget.get("limit") is None:
        return dict(status="unknown", detail="statistic or limit not stated")
    if stat not in observed:
        extra = " (mean error cannot satisfy a max-error requirement)" if stat == "max" and "mean" in observed else ""
        return dict(status="unknown", detail="required statistic %r not observed%s" % (stat, extra))
    ok = observed[stat] <= budget["limit"]
    return dict(status="ok" if ok else "mismatch", detail="%s error %r limit %r" % (stat, observed[stat], budget["limit"]))


def _compare_field(rule, expected, actual):
    """Return (status, detail); status in ok / mismatch / unknown."""
    if rule is None:
        return "unknown", "no comparison rule stated for field"
    if not isinstance(rule, dict):
        return "unknown", "invalid comparison rule"
    metric = rule.get("metric")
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
    domain = rule.get("domain")
    if domain is not None and (not isinstance(domain, dict)
                               or any(type(v) not in (int, float) or not math.isfinite(v)
                                      for v in domain.values() if v is not None)):
        return "unknown", "invalid ErrorBudget domain"
    if domain is not None and isinstance(expected, (int, float)):
        lo, hi = domain.get("min"), domain.get("max")
        if (lo is not None and expected < lo) or (hi is not None and expected > hi):
            return "unknown", "expected value outside ErrorBudget domain"
    if metric == "exact":
        if isinstance(expected, bool) != isinstance(actual, bool):
            return "mismatch", "exact: boolean vs non-boolean"
        return ("ok" if expected == actual else "mismatch"), "exact"
    if metric == "bit_exact":
        if isinstance(expected, float) or isinstance(actual, float):
            if not (isinstance(expected, float) and isinstance(actual, float)):
                return "mismatch", "bit_exact: float vs non-float"
            same = struct.pack(">d", expected) == struct.pack(">d", actual)
        else:
            same = type(expected) is type(actual) and expected == actual
        return ("ok" if same else "mismatch"), "bit_exact"
    if metric == "ulp":
        limit = rule.get("limit")
        if type(limit) not in (int, float) or not math.isfinite(limit) or limit < 0:
            return "unknown", "ulp metric without a valid limit"
        if rule.get("format") != "float64" or not isinstance(expected, float) or not isinstance(actual, float):
            return "unknown", "ulp metric needs format=float64 and float values"
        dist = abs(_ordered(expected) - _ordered(actual))
        return ("ok" if dist <= limit else "mismatch"), "ulp err=%r limit=%r" % (dist, limit)
    if metric in ("abs", "rel"):
        limit = rule.get("limit")
        if type(limit) not in (int, float) or not math.isfinite(limit) or limit < 0:
            return "unknown", metric + " metric without a valid limit"
        if type(expected) not in (int, float) or type(actual) not in (int, float):
            return "unknown", metric + " metric requires numeric values"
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
        self._pending = {}  # acceptOrder -> expectation, in acceptance order
        self._by_key = {}  # (key, epoch) -> acceptOrder -> expectation
        self._done = set()
        self._dut_fields = {}  # retain objects so Python cannot reuse their ids
        self._unclaimed = {}
        self.results = []

    def accept(self, key, fields, origin, time=0, source_refs=(), profile_id=None):
        """Register an expected transaction at its accept event. Expectations must not be derived from DUT output.

        Beyond the origin label, an expectation is rejected when it is the very object a DUT response carried, or
        when it equals a DUT response for the same key and epoch that no expectation had claimed (copied after the fact).
        """
        if origin not in ORIGINS:
            raise ValueError("expected values must come from the spec or approved input, not %r" % (origin,))
        if id(fields) in self._dut_fields:
            raise ValueError("expected fields are the DUT response object")
        if dict(fields) in self._unclaimed.get((key, self.epoch), ()):
            raise ValueError("expected fields copy an unclaimed DUT response")
        self._seq += 1
        exp = dict(key=key, epoch=self.epoch, acceptOrder=self._seq, expectedFields=dict(fields),
                   sourceRefs=list(source_refs), acceptTime=time, profileId=profile_id)
        self._pending[self._seq] = exp
        self._by_key.setdefault((key, self.epoch), {})[self._seq] = exp
        return exp

    def _remove_pending(self, exp):
        order = exp["acceptOrder"]
        self._pending.pop(order)
        bucket = self._by_key[(exp["key"], exp["epoch"])]
        bucket.pop(order)
        if not bucket:
            del self._by_key[(exp["key"], exp["epoch"])]

    def reset(self, time=0):
        """Advance epoch. Pending old-epoch expectations are flushed, retained, or left unknown per resetRule."""
        rule = self.policy.get("resetRule")
        self.epoch += 1
        for exp in list(self._pending.values()):
            if exp["epoch"] == self.epoch:
                continue
            if rule == "flush":
                self._remove_pending(exp)
                self._emit("flushed", exp, None, [], dict(time=time))
            elif rule != "retain":
                exp["resetUnknown"] = True

    def _emit(self, cls, exp, actual, mismatches, evidence):
        r = dict(expectedRef=exp and (exp["key"], exp["epoch"], exp["acceptOrder"]), actualRef=actual and actual.get("ref"),
                 classification=cls, fieldMismatches=mismatches, timeEvidence=evidence)
        self.results.append(r)
        return r

    def respond(self, key, fields, epoch=None, time=0, ref=None, profile_id=None):
        actual = dict(key=key, fields=dict(fields), ref=ref)
        epoch = self.epoch if epoch is None else epoch
        ev = dict(time=time)
        self._dut_fields[id(fields)] = fields
        if not self.policy.get("supported", True):
            return self._emit("unknown", None, actual,
                              [dict(field=None, status="unknown", detail="identityScope or matchingRule not supported")], ev)
        same = list(self._by_key.get((key, epoch), {}).values())
        if not same:
            self._unclaimed.setdefault((key, epoch), []).append(dict(fields))
        if profile_id is not None and any(e["profileId"] is not None and e["profileId"] != profile_id for e in same):
            return self._emit("unknown", same[0], actual,
                              [dict(field=None, status="unknown", detail="expectation recorded for a different profile")], ev)
        if not same:
            if (key, epoch) in self._done:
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
            self._remove_pending(chosen)
            self._done.add((chosen["key"], chosen["epoch"]))
            return self._emit("order_violation", chosen, actual, [], ev)
        overall, mism = compare_fields(self.policy, chosen["expectedFields"], fields)
        res = dict(ok="match", mismatch="value_mismatch", unknown="unknown")[overall]
        order = self._cross_id_order(chosen)
        if res == "match" and order != "ok":
            res = order
        self._remove_pending(chosen)
        self._done.add((chosen["key"], chosen["epoch"]))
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
        cross = (self.policy.get("orderingRule") or {}).get("crossId")
        if cross == "free":
            return "ok"
        earlier = False
        for order, exp in self._pending.items():
            if order >= chosen["acceptOrder"]:
                break
            if exp["epoch"] == chosen["epoch"] and exp["key"] != chosen["key"]:
                earlier = True
                break
        if not earlier:
            return "ok"
        if cross == "ordered":
            return "order_violation"
        return "unknown"

    def finish(self, now, terminated=False):
        """Classify remaining expectations. Missing is confirmed only after timeout; at end without it, a candidate only."""
        timeout = (self.policy.get("timeoutRule") or {}).get("deadline")
        out = []
        for exp in self._pending.values():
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
    for key in ("sharedImplementationDigests", "rtlDependencies"):
        value = model.get(key)
        if key in model and (not isinstance(value, list)
                             or not all(isinstance(v, str) and v for v in value)):
            missing.append(key)
    if "derivedFromDut" in model and type(model["derivedFromDut"]) is not bool:
        missing.append("derivedFromDut")
    if missing:
        return dict(status=UNKNOWN, independentOracle=False,
                    reasons=["independence not recorded: " + ", ".join(missing)])
    return dict(status="no_recorded_dependency", independentOracle=False,
                reasons=["no dependency recorded; review still required"])


def classify_evidence(evidence, model, snapshot_id, profile_id):
    """Decide whether run evidence counts for the current model version, snapshot and profile."""
    if (evidence.get("demo") or str(evidence.get("provenance") or "").lower() in ("demo", "synthetic", "not_run")
            or evidence.get("status") in (None, "not_run")):
        return dict(state="excluded", reason="not-run or demo evidence is not a result")
    if evidence.get("snapshotId") != snapshot_id or evidence.get("profileId") != profile_id:
        return dict(state="excluded", reason="different snapshot or profile")
    if evidence.get("status") not in ("pass", "fail", "error", "timeout"):
        return dict(state=UNKNOWN, reason="execution status not recognized")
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
                if not e.get("demo") and e.get("status") in ("pass", "fail", "error", "timeout")]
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


REFERENCE_KINDS = ("source", "code", "formula", "monitor", "scoreboard", "expected", "actual", "evidence")


def reference_graph(entries, snapshot_id, profile_id):
    """Project manually registered links for this context only. No artifact is executed or fetched."""
    if not isinstance(entries, list) or len(entries) > 200:
        raise ValueError("referenceEntries must be an array of at most 200 entries")
    seen, current, excluded = set(), [], []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("invalid reference entry")
        rid, kind, refs = entry.get("id"), entry.get("kind"), entry.get("refs", [])
        if (not isinstance(rid, str) or not rid or len(rid) > 160 or rid in seen
                or kind not in REFERENCE_KINDS or not isinstance(refs, list)
                or len(refs) > 200 or not all(isinstance(r, str) and 0 < len(r) <= 160 for r in refs)):
            raise ValueError("invalid or duplicate reference entry")
        seen.add(rid)
        if not snapshot_id or not profile_id or (entry.get("snapshotId"), entry.get("profileId")) != (snapshot_id, profile_id):
            excluded.append(rid)
            continue
        label = entry.get("label", rid)
        if not isinstance(label, str) or len(label) > 1000:
            raise ValueError("invalid reference label")
        current.append(dict(id=rid, kind=kind, label=label, refs=refs))
    graph = cross_references(current)
    return dict(entries=[dict(id=e["id"], kind=e["kind"], label=e["label"],
                              links=graph["links"][e["id"]]) for e in current],
                dangling=graph["dangling"], excluded=excluded)


def build_scoreboard_links(rows, known_anchors=None, known_chain=None):
    """Forward (result -> anchor/code/evidence/chain) and backward (anchor/chain/evidence -> results) links.

    When known_anchors or known_chain is given, an ID outside it is rejected; without it IDs are not verified.
    """
    fwd, back = {}, {}
    for row in rows:
        result = row.get("result")
        if not isinstance(result, str) or not result:
            raise ValueError("link row needs a result id")
        if result in fwd:
            raise ValueError("duplicate result id %r" % (result,))
        anchor = row.get("spec_anchor")
        if anchor and known_anchors is not None and anchor not in known_anchors:
            raise ValueError("unresolved spec anchor %r" % (anchor,))
        fwd[result] = {k: row.get(k) for k in ("spec_anchor", "code_ref", "evidence")}
        for k in ("spec_anchor", "evidence"):
            if row.get(k):
                back.setdefault(row[k], []).append(result)
        for kind in CHAIN_KINDS:
            link = row.get(kind)
            if link is None:
                continue
            if known_chain is not None and link not in known_chain.get(kind, ()):
                raise ValueError("unresolved %s %r" % (kind, link))
            fwd[result][kind] = link
            back.setdefault(link, []).append(result)
    return fwd, back


def runner_decision(runner):
    """Model auto-execution is deferred: only a later-phase, explicitly permitted runner may run."""
    if not isinstance(runner, dict) or runner.get("permitted") is not True:
        return dict(allowed=False, reason="no permitted runner")
    if runner.get("phase") != "later":
        return dict(allowed=False, reason="automatic execution is not in MVP scope")
    return dict(allowed=True, reason="")



def evaluate_events(model, snapshot_id, profile_id):
    """Evaluate explicitly registered transactions in recorded order, without running a model."""
    events = model.get("events")
    if events is None:
        return dict(status="unknown", reason="events_not_registered", results=[], pending=[])
    if not isinstance(events, list) or len(events) > 2000:
        raise ValueError("events must be an array of at most 2000 entries")
    policy = model.get("policy")
    if not isinstance(policy, dict):
        return dict(status="unknown", reason="policy_not_registered", results=[], pending=[])
    if isinstance(policy.get("fieldRules"), list):
        policy = to_runtime_policy(policy)
    run_id = model.get("runId")
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("registered events require a runId")
    board, last, ended = Scoreboard(policy), -1, False
    for event in events:
        if (not isinstance(event, dict) or event.get("snapshotId") != snapshot_id
                or event.get("profileId") != profile_id or event.get("runId") != run_id):
            raise ValueError("event snapshot or profile mismatch")
        time = event.get("time")
        if type(time) is not int or time < last or time < 0 or ended:
            raise ValueError("invalid event order or time")
        last = time
        kind = event.get("kind")
        if kind in ("accept", "response"):
            key, fields = event.get("key"), event.get("fields")
            if not isinstance(key, str) or not key or not isinstance(fields, dict):
                raise ValueError("transaction requires a key and fields")
            if kind == "accept":
                refs = event.get("sourceRefs")
                if not isinstance(refs, list) or not refs or not all(isinstance(r, str) and r for r in refs):
                    raise ValueError("expected transaction requires source references")
                board.accept(key, fields, event.get("origin"), time, refs, profile_id)
            else:
                epoch = event.get("epoch")
                if epoch is not None and (type(epoch) is not int or epoch < 0 or epoch > board.epoch):
                    raise ValueError("invalid response epoch")
                board.respond(key, fields, epoch, time, event.get("ref"), profile_id)
        elif kind == "reset":
            board.reset(time)
        elif kind == "end":
            ended = True
        else:
            raise ValueError("unknown event kind")
    return dict(status="evaluated", results=board.results,
                pending=board.finish(max(last, 0), terminated=ended))

def view(model, rtl_digests, evidence, runner, snapshot_id, profile_id):
    """Read-only judgement for the API/Viewer, pinned to snapshot and profile. Nothing is run."""
    if not isinstance(model, dict):
        raise ValueError("model must be an object")
    for key, expected in (("snapshotId", snapshot_id), ("profileId", profile_id)):
        if key in model and model[key] != expected:
            raise ValueError("model snapshot or profile mismatch")
    if not isinstance(rtl_digests, list) or not isinstance(evidence, list):
        raise ValueError("rtlDigests and evidence must be arrays")
    ids = [e.get("id") if isinstance(e, dict) else None for e in evidence]
    if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("every evidence entry needs a unique string id")
    items = []
    for e in evidence:
        c = classify_evidence(e, model, snapshot_id, profile_id)
        items.append(dict(id=e["id"], state=c["state"], reason=c["reason"], kept=c.get("kept", False)))
    return dict(snapshotId=snapshot_id, profileId=profile_id,
                independence=assess_independence(model, rtl_digests),
                evidence=items,
                references=reference_graph(model.get("referenceEntries", []), snapshot_id, profile_id),
                runner=runner_decision(runner), matching=evaluate_events(model, snapshot_id, profile_id))


_CANDIDATE_CLASS = {"match": "matched", "value_mismatch": "wrong-value", "order_violation": "order-violation",
                    "stale_epoch": "stale-epoch"}


def to_runtime_policy(policy):
    """Convert a candidate ComparisonPolicy (fieldRules as a list of FieldRule) to the Scoreboard policy shape."""
    rules = {}
    for rule in policy.get("fieldRules", []):
        if rule["fieldRef"] in rules:
            raise ValueError("duplicate fieldRef %r" % (rule["fieldRef"],))
        rules[rule["fieldRef"]] = {k: v for k, v in rule.items() if k != "fieldRef"}
    supported = policy.get("identityScope") in IDENTITY_SCOPES and policy.get("matchingRule") in MATCHING_RULES
    return dict(orderingRule=policy.get("orderingRule"), resetRule=policy.get("resetRule"),
                timeoutRule=policy.get("timeoutRule"), fieldRules=rules, supported=supported)


def to_match_result(result):
    """Express a Scoreboard result as a candidate MatchResult with string refs and fieldRef entries."""
    out = dict(classification=_CANDIDATE_CLASS.get(result["classification"], result["classification"]),
               fieldMismatches=[dict(m, fieldRef=m.get("field")) for m in result["fieldMismatches"]],
               timeEvidence=result["timeEvidence"])
    if result["expectedRef"] is not None:
        out["expectedRef"] = "%s@%s#%s" % tuple(result["expectedRef"])
    if result["actualRef"] is not None:
        out["actualRef"] = result["actualRef"]
    return out
