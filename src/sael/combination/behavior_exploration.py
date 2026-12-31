"""GUI-011 動作探索の判定核。波形描画ではなく、event/interval関係、探索空間、frontier、保存競合を扱う。
未指定時刻を0にせず、未定義next stateを暗黙holdにせず、有界探索結果を無限の保証にしない。"""
import hashlib
import itertools

REL = ("before", "after", "same_edge", "during", "overlap", "interrupted_by")
VALUE_KINDS = ("0", "1", "X", "Z", "unknown", "undefined", "dont_care")
PREVIEW_ORIGIN = "spec-model-preview"


def unknown(reason, **extra):
    return {"status": "unknown", "reason": reason, **extra}


def make_event(stable_id, kind, instance, domain, cycle=None, *, transaction_id=None,
               sample_phase=None, guard=None, effect=None, source_anchor=None):
    return {"stableId": stable_id, "kind": kind, "instance": instance, "transactionId": transaction_id,
            "domain": domain, "cycle": cycle, "samplePhase": sample_phase, "guard": guard,
            "effect": effect, "sourceAnchor": source_anchor, "origin": PREVIEW_ORIGIN}


def make_interval(start, end, *, start_inclusive=True, end_inclusive=True, kind="interval"):
    return {"kind": kind, "start": start, "end": end,
            "startInclusive": start_inclusive, "endInclusive": end_inclusive}


def _interval_bounds(iv):
    """Inclusive bounds without allocating a set proportional to the span."""
    a, b = iv["start"]["cycle"], iv["end"]["cycle"]
    if a is None or b is None:
        return None
    lo = a if iv["startInclusive"] else a + 1
    hi = b if iv["endInclusive"] else b - 1
    return lo, hi


def interval_cycles(iv):
    """端点包含規約に従う整数cycle集合。端点cycle不明ならNone。"""
    bounds = _interval_bounds(iv)
    if bounds is None:
        return None
    lo, hi = bounds
    return set(range(lo, hi + 1))


def _domains(items):
    ds = set()
    for x in items:
        ds.add(x["start"]["domain"] if "start" in x else x["domain"])
        if "end" in x:
            ds.add(x["end"]["domain"])
    return ds


def _cycle_sets(a, b, timebase):
    """同domain、または明示timebaseがある場合のみ比較可能。timebaseは {domain: cycle->共通tick関数} 相当のdict。"""
    if len(_domains([a, b])) > 1:
        if not timebase:
            return None, unknown("cross-domain-timebase-required")
        return None, unknown("cross-domain-conversion-unsupported")
    return True, None


def check_relation(a, b, rel, *, timebase=None, min_gap=None, max_gap=None, gap_unit=None):
    """a,b は event または interval。判定不能は unknown(0扱いにしない)。"""
    if rel not in REL:
        raise ValueError(f"invalid relation: {rel!r}")
    if (any(type(v) is not int or v < 0 for v in (min_gap, max_gap) if v is not None)
            or min_gap is not None and max_gap is not None and min_gap > max_gap):
        raise ValueError("invalid gap bounds")
    if len(_domains([a, b])) > 1 and timebase is not None:
        from .clock_schedule import compare_events
        return compare_events(a, b, rel, timebase, min_gap=min_gap, max_gap=max_gap, gap_unit=gap_unit)
    if gap_unit not in (None, 'cycle'):
        return unknown('same-domain-gap-unit-unsupported')
    ok, err = _cycle_sets(a, b, timebase)
    if err:
        return err
    if "start" in a or "start" in b:
        if rel in ("before", "after"):
            def bounds(item):
                if "start" in item:
                    return _interval_bounds(item)
                cycle = item["cycle"]
                return None if cycle is None else (cycle, cycle)
            aa, bb = bounds(a), bounds(b)
            if aa is None or bb is None:
                return unknown("cycle-unspecified")
            if aa[0] > aa[1] or bb[0] > bb[1]:
                return unknown("empty-interval")
            gap = bb[0] - aa[1] if rel == "before" else aa[0] - bb[1]
            sat = gap > 0 and (min_gap is None or gap >= min_gap) and (max_gap is None or gap <= max_gap)
            return {"status": "satisfied" if sat else "violated"}
        if min_gap is not None or max_gap is not None:
            return unknown("gap-not-supported-for-relation")
        return _interval_relation(a, b, rel)
    ca, cb = a["cycle"], b["cycle"]
    if ca is None or cb is None:
        return unknown("cycle-unspecified")
    if rel == "interrupted_by":
        return unknown("interrupted_by-needs-interval")
    if rel == "same_edge":
        sat = ca == cb and (min_gap is None or min_gap <= 0) and (max_gap is None or max_gap >= 0)
    elif rel == "before":
        gap = cb - ca
        sat = gap > 0 and (min_gap is None or gap >= min_gap) and (max_gap is None or gap <= max_gap)
    elif rel == "after":
        gap = ca - cb
        sat = gap > 0 and (min_gap is None or gap >= min_gap) and (max_gap is None or gap <= max_gap)
    else:
        return unknown("relation-needs-interval")
    return {"status": "satisfied" if sat else "violated"}


def _interval_relation(a, b, rel):
    if rel == "interrupted_by":
        if "start" not in a or "start" in b:
            return unknown("interrupted_by-needs-interval-and-event")
        cs = _interval_bounds(a)
        if cs is None or b["cycle"] is None:
            return unknown("cycle-unspecified")
        lo, hi = cs
        # Interruption precedes the original end event. An exclusive end
        # already removes that event from hi, so do not subtract it twice.
        sat = lo <= b["cycle"] <= hi and b["cycle"] < a["end"]["cycle"]
        return {"status": "satisfied" if sat else "violated"}
    if rel == "during":
        ev, iv = (a, b) if "start" in b else (b, a)
        if "start" not in iv:
            return unknown("during-needs-interval")
        cs = _interval_bounds(iv)
        if cs is None:
            return unknown("cycle-unspecified")
        if "start" in ev:
            ce = _interval_bounds(ev)
            if ce is None:
                return unknown("cycle-unspecified")
            contained = ce[0] > ce[1] or (cs[0] <= ce[0] and ce[1] <= cs[1])
            return {"status": "satisfied" if contained else "violated"}
        if ev["cycle"] is None:
            return unknown("cycle-unspecified")
        return {"status": "satisfied" if cs[0] <= ev["cycle"] <= cs[1] else "violated"}
    if rel == "overlap":
        if "start" not in a or "start" not in b:
            return unknown("overlap-needs-two-intervals")
        ca, cb = _interval_bounds(a), _interval_bounds(b)
        if ca is None or cb is None:
            return unknown("cycle-unspecified")
        overlap = max(ca[0], cb[0]) <= min(ca[1], cb[1])
        return {"status": "satisfied" if overlap else "violated"}
    return unknown("relation-not-supported-for-intervals")


def classify_value(v):
    """4-state/未知/未定義/don't care を相互に潰さない。"""
    if v in ("0", "1", "X", "Z"):
        return v
    if v in (None, "unknown"):
        return "unknown"
    if v == "undefined":
        return "undefined"
    if v in ("?", "dont_care"):
        return "dont_care"
    raise ValueError(f"unclassifiable value: {v!r}")


def compare_value(expected, actual):
    e, a = classify_value(expected), classify_value(actual)
    if e == "dont_care":
        return {"status": "match", "reason": "dont_care"}
    if e in ("X", "Z", "unknown", "undefined") or a in ("X", "Z", "unknown", "undefined"):
        return unknown("non-definite-value", expected=e, actual=a)
    return {"status": "match" if e == a else "mismatch"}


def next_state(transitions, state, event):
    """transitions: {(state,event): {"next":..., "sourceRef":...}} / holdは根拠付き明示のみ。"""
    rule = transitions.get((state, event))
    if rule is None:
        return {"status": "undefined", "state": None, "reason": "no-transition-rule"}
    if rule.get("hold") and not rule.get("sourceRef"):
        return {"status": "undefined", "state": None, "reason": "hold-without-source"}
    return {"status": "defined", "state": state if rule.get("hold") else rule["next"]}


def reachability_claim(kind, *, assumptions=None, evidence=None, bound=None):
    """kind: sat/unsat/timeout。unsatは同一bound・仮定限定。unreachable断定は証拠と仮定が必須。"""
    if kind == "sat":
        return {"status": "witness-found", "scope": "model"}
    if kind == "timeout":
        return {"status": "unknown", "reason": "timeout"}
    if kind != "unsat":
        raise ValueError(kind)
    if bound is None:
        return unknown("bound-unspecified")
    out = {"status": "no-witness-within-bound", "bound": bound, "assumptions": list(assumptions or []),
           "unreachable": False}
    if assumptions and evidence:
        out["unreachableCandidate"] = True
    return out


def raw_sequence_count(initial_states, alphabet_size, horizon, *, up_to=False):
    """I*K^H。up_toは長さ1..Hの合計。未知の分母はNone。"""
    if initial_states is None or alphabet_size is None:
        return None
    if up_to:
        return initial_states * sum(alphabet_size ** j for j in range(1, horizon + 1))
    return initial_states * alphabet_size ** horizon


def iter_sequences(alphabet, horizon, start=0):
    """辞書順の遅延列挙。start番目から再開でき、全列をlistにしない。"""
    k = len(alphabet)
    total = k ** horizon
    for n in range(start, total):
        digits, x = [], n
        for _ in range(horizon):
            x, d = divmod(x, k)
            digits.append(alphabet[d])
        yield n, tuple(reversed(digits))


def page_sequences(plan, cursor=0, limit=100):
    """plan: {id, revision, alphabet, horizon}。cursor pagingとfrontierを返す。"""
    total = len(plan["alphabet"]) ** plan["horizon"]
    items = list(itertools.islice(iter_sequences(plan["alphabet"], plan["horizon"], cursor), limit))
    nxt = cursor + len(items)
    return {"items": items, "frontier": make_frontier(plan, nxt, total)}


def make_frontier(plan, next_ordinal, total):
    return {"planRef": plan["id"], "revision": plan["revision"], "nextChildOrdinal": next_ordinal,
            "remaining": total - next_ordinal, "status": "complete" if next_ordinal >= total else "partial"}


def resume(plan, frontier):
    """旧revisionのfrontierは失効し、旧結果を新計画へ混ぜない。"""
    if frontier["planRef"] != plan["id"] or frontier["revision"] != plan["revision"]:
        return {"status": "stale", "reason": "plan-revision-mismatch", "cursor": None}
    return {"status": "ok", "cursor": frontier["nextChildOrdinal"]}


def merge_results(old, new, key="sequenceId"):
    """再探索時、同じsequenceIdを二重計上しない。新しい結果で置換し、置換数を返す。"""
    merged = {r[key]: r for r in old}
    replaced = sum(1 for r in new if r[key] in merged)
    for r in new:
        merged[r[key]] = r
    return {"results": list(merged.values()), "replaced": replaced}


def can_reduce_order(a, b):
    """部分順序削減は独立性の根拠が全部ある場合のみ。判定不能は両順序を残す。"""
    ev = a.get("independence") or {}
    needed = ("noMutualEnable", "equivalentState", "noTimingDependency")
    if all(ev.get(k) is True for k in needed):
        return {"reduce": True, "keepBoth": False}
    return {"reduce": False, "keepBoth": True, "missing": [k for k in needed if ev.get(k) is not True]}


DMA_BASELINE = ("AW_ACCEPT", "W_ACCEPT", "LAST_W_ACCEPT", "B_ACCEPT")
DMA_RESET_POSITIONS = ("before_AW", "same_edge_AW", "after_AW_before_W", "mid_W", "same_edge_LAST_W",
                       "waiting_B", "same_edge_B", "after_B")


def reset_insertion_candidates(spec_expectations=None):
    """各候補は独立sequence ID。仕様に期待がない候補の期待波形は未定義のまま(0/初期値で埋めない)。"""
    spec_expectations = spec_expectations or {}
    out = []
    for i, pos in enumerate(DMA_RESET_POSITIONS):
        exp = spec_expectations.get(pos)
        out.append({"sequenceId": f"SEQ-DMA-RST-{i + 1:02d}", "position": pos, "baseline": list(DMA_BASELINE),
                    "expected": exp if exp is not None else "undefined",
                    "status": "defined" if exp is not None else "undefined-by-spec"})
    return out


def snap_cycle(time, *, domain_period, asynchronous):
    """非同期eventはedgeへsnapしない。"""
    if asynchronous:
        return {"time": time, "snapped": False}
    return {"time": round(time / domain_period) * domain_period, "snapped": True}


def downsample(transitions_by_pixel):
    """集約時に消えた遷移数を明示する。transitions_by_pixel: 各bucket内の遷移数。"""
    lost = sum(max(n - 1, 0) for n in transitions_by_pixel)
    return {"buckets": len(transitions_by_pixel), "lostTransitions": lost, "aggregated": lost > 0}


def assert_external_send(settings, payload):
    """外部送信は既定無効。"""
    if not settings.get("externalSendEnabled", False):
        return {"allowed": False, "reason": "external-send-disabled"}
    return {"allowed": True, "preview": sorted(payload)}


class FindingStore:
    """CAS + idempotency。失敗時はdraftを保持し、二重保存しない。"""

    def __init__(self):
        self.version = 0
        self.items = {}
        self._keys = {}
        self.drafts = {}

    def save(self, finding, *, expected_version, idempotency_key):
        required = ("sequenceId", "eventId", "clockDomain", "samplePhase", "condition", "snapshotId", "anchor")
        miss = [k for k in required if not finding.get(k)]
        if miss:
            self.drafts[idempotency_key] = finding
            return {"status": "rejected", "missing": miss, "draftKept": True}
        if idempotency_key in self._keys:
            return {"status": "duplicate", "id": self._keys[idempotency_key], "version": self.version}
        if expected_version != self.version:
            self.drafts[idempotency_key] = finding
            return {"status": "conflict", "currentVersion": self.version, "draftKept": True}
        fid = "F-" + hashlib.sha256(idempotency_key.encode()).hexdigest()[:8]
        self.version += 1
        self.items[fid] = dict(finding)
        self._keys[idempotency_key] = fid
        self.drafts.pop(idempotency_key, None)
        return {"status": "saved", "id": fid, "version": self.version}


def apply_ai_result(view_state, result):
    """AI結果はfocus/cursorを変更せず、承認にもしない。"""
    out = dict(view_state)
    out["aiResults"] = list(view_state.get("aiResults", [])) + [{**result, "approved": False}]
    return out


def match_run(expected_run, actual_run):
    """別runを代用せず、旧版は明示する。"""
    if actual_run["runId"] != expected_run["runId"]:
        return unknown("run-mismatch")
    if actual_run.get("snapshotId") != expected_run.get("snapshotId"):
        return {"status": "stale", "reason": "snapshot-mismatch"}
    return {"status": "ok"}
