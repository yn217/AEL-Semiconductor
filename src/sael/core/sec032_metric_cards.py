"""SEC-032 metric card contract (issue #629 section 3/5): 24 metrics in 6 groups.

Cards are built from caller-supplied expected/numerator ID sets; the Gate state
is never computed here (backend SEC-026 result is carried as-is).
"""
GROUPS = {
    "原文管理": ["COV-001", "COV-002", "COV-003"],
    "要求抽出": ["COV-004", "COV-005", "COV-006", "COV-007", "COV-008"],
    "分析・レビュー": ["COV-009", "COV-010", "COV-011", "COV-012", "COV-013"],
    "動作網羅性": ["COV-014", "COV-015", "COV-016", "COV-017", "COV-018"],
    "形式検査・指摘": ["COV-019", "COV-020"],
    "設計・検証": ["COV-021", "COV-022", "COV-023", "COV-024"],
}
METRIC_IDS = [m for ms in GROUPS.values() for m in ms]
DENOMINATOR_STATES = {"FIXED", "PROVISIONAL", "UNKNOWN", "SUPERSEDED"}


def metric_group(metric_id):
    base = "-".join(metric_id.split("-")[:2])
    for g, ms in GROUPS.items():
        if base in ms:
            return g
    raise ValueError("unknown metric: %s" % metric_id)


def display_ratio(ratio, state):
    """Rounded text only; 100.00% is shown only when the ratio is exactly 1."""
    if ratio is None:
        return "UNKNOWN" if state == "UNKNOWN" else "N/A"
    pct = round(ratio * 100, 2)
    if pct >= 100 and ratio < 1:
        pct = 99.99
    return "%.2f%%" % pct + (" (PROVISIONAL)" if state == "PROVISIONAL" else "")


def metric_card(metric_id, scope, policy_revision, expected, done, state,
                approved_exclusions=(), upstream_blockers=(), as_of=None,
                evidence_ref=None, snapshot_id=None):
    """expected/done/approved_exclusions are ID collections (deduplicated as sets)."""
    group = metric_group(metric_id)
    if state not in DENOMINATOR_STATES:
        raise ValueError("invalid denominatorState: %r" % (state,))
    exp, ex = set(expected), set(approved_exclusions)
    den_set = exp - ex
    num_set = set(done) & den_set
    denominator = len(den_set)
    known = state != "UNKNOWN" and denominator > 0
    ratio = len(num_set) / denominator if known else None
    remaining = sorted(den_set - num_set, key=str)
    return dict(
        metricId=metric_id, group=group, scope=scope,
        policyRevision=policy_revision, snapshotId=snapshot_id,
        denominatorState=state,
        numerator=len(num_set) if known else None,
        denominator=denominator if known else None,
        ratio=ratio, display=display_ratio(ratio, state),
        approvedExclusionCount=len(ex & exp), remainingCount=len(remaining),
        remainingRefs=remaining, upstreamBlockers=list(upstream_blockers),
        asOf=as_of, evidenceRef=evidence_ref,
        complete=bool(known and state == "FIXED" and not remaining and not upstream_blockers),
    )


def build_dashboard(snapshot_id, cards, gate_result=None):
    """Reject cards from another snapshot; no cross-metric score is produced."""
    for c in cards:
        if c["snapshotId"] != snapshot_id:
            raise ValueError("mixed snapshot: %s vs %s" % (c["snapshotId"], snapshot_id))
    ids = [c["metricId"] for c in cards]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate metric card")
    return dict(snapshotId=snapshot_id, cards=cards, gate=gate_result,
                missingMetrics=[m for m in METRIC_IDS if m not in ids])


def union_rollup(children):
    """Parent counts the union of child ID sets (shared requirements counted once)."""
    exp, done, included = set(), set(), set()
    for c in children:
        child_expected = set(c["expected"])
        exp |= child_expected
        done |= set(c["done"]) & child_expected
        included |= child_expected - set(c.get("exclusions", ()))
    return exp, done, exp - included
