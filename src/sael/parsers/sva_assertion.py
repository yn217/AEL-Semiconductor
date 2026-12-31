"""SVA assertion support: timing/evidence contract for adapter rows (docs/59 9.2)
and result evaluation (docs/59 9.3).

Pure interpretation of already-extracted syntax spans. Anything not stated by the
spec or not derivable from the syntax is returned as "unknown".
"""
import re

SEQUENCE_KINDS = {"DelayedSequenceExpr", "DelayedSequenceElement", "SequenceRepetition",
                  "ConsecutiveRepetition", "NonconsecutiveRepetition", "GotoRepetition",
                  "FirstMatchSequenceExpr", "ThroughoutSequenceExpr", "WithinSequenceExpr",
                  "IntersectSequenceExpr"}
OFFSETS = {"|->": 0, "|=>": 1}
TEMPORAL_LIMIT = 16
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")
UNKNOWN = "unknown"


def compare_spec_syntax(row, spec, *, syntax_complete=True):
    """Compare explicit checkpoint expectations to extracted SVA syntax.

    This is a syntax comparison only. It cannot establish equivalence, binding,
    reachability or a passing assertion. An explicit None means no operator or
    disable; a missing field means the specification has not stated it.
    """
    fields = ('kind', 'operator', 'antecedent', 'consequent', 'clock', 'disable_iff', 'sample_phase')
    refs = spec.get('sourceAnchorRefs') if isinstance(spec, dict) else None
    anchored = isinstance(refs, list) and bool(refs) and all(isinstance(r, str) and r.strip() for r in refs)
    components = row.get('components') or {}
    clock = components.get('clock')
    direct = bool(components.get('antecedent') or components.get('expression')) and not row.get('reference')
    actual = dict(kind=row.get('kind'))
    if syntax_complete and direct:
        actual['operator'] = components.get('implication')
        for field in ('antecedent', 'consequent'):
            component = components.get(field)
            if isinstance(component, dict) and not component.get('truncated'):
                actual[field] = component.get('text')
    if syntax_complete and isinstance(clock, dict) and not clock.get('truncated'):
        actual['clock'] = clock.get('text')
        actual['sample_phase'] = 'preponed_sampled_values'
        disable = components.get('disable')
        if disable is None:
            actual['disable_iff'] = None
        elif isinstance(disable, dict) and not disable.get('truncated'):
            actual['disable_iff'] = disable.get('text')

    def tokens(text):
        # Preserve quoted strings and compound operators when ignoring whitespace.
        return re.findall(r'"(?:\\.|[^"\\])*"|\\[^\s]+|[A-Za-z_$][A-Za-z0-9_$]*|'
                          r"\d[\w']*|\|->|\|=>|===|!==|==\?|!=\?|==|!=|<=|>=|&&|\|\||"
                          r'\+\+|--|<<|>>|::|##|[^\s]', text)

    checks = []
    for name in fields:
        expected = spec.get(name) if anchored else None
        observed = actual.get(name)
        valid = (isinstance(spec, dict) and name in spec and name in actual and
                 (isinstance(expected, str) and bool(expected.strip()) or
                  expected is None and name in ('operator', 'disable_iff')))
        if not anchored or not syntax_complete or not valid:
            status = 'unknown'
        elif isinstance(expected, str) and isinstance(observed, str) and name in ('antecedent', 'consequent', 'clock', 'disable_iff'):
            status = 'match' if tokens(expected) == tokens(observed) else 'mismatch'
        else:
            status = 'match' if expected == observed else 'mismatch'
        checks.append(dict(field=name, expected=expected, observed=observed, status=status))
    statuses = {c['status'] for c in checks}
    return dict(status='mismatch' if 'mismatch' in statuses else 'unknown' if 'unknown' in statuses else 'match',
                checks=checks, sourceAnchorRefs=list(refs) if anchored else [], autoPass=False,
                level='syntax_only')


def _inside(inner, outer):
    a = (inner["startLine"], inner["startColumn"])
    b = (inner["endLine"], inner["endColumn"])
    return (outer["startLine"], outer["startColumn"]) <= a and b <= (outer["endLine"], outer["endColumn"])


def _spans(row):
    c = row.get("components", {})
    sampled = [dict(text=t["text"], span=t["span"]) for t in c.get("temporal", [])
               if t["kind"] == "InvocationExpression"]
    return dict(clocking=c.get("clock"), disableIff=c.get("disable"), antecedent=c.get("antecedent"),
                consequent=c.get("consequent"), sampledValueFunctions=sampled)


def _unknown_row(row, reason):
    return dict(status=UNKNOWN, reason=reason, kind=row.get("kind"), name=row.get("name", ""),
                spans=_spans(row), relation=None)


def interpret(row):
    """Return the time/evidence contract for one adapter row."""
    kind = row.get("kind")
    if kind == "bind":
        c = row.get("components", {})
        return dict(status="structural", kind=kind, name=row.get("name", ""), relation=None,
                    spans=dict(bindTarget=c.get("target"), bindInstantiation=c.get("instantiation")),
                    note="bind is a placement, not a timing relation; per-target instances are not merged")
    if kind not in ("assert", "assume", "cover", "restrict", "property"):
        return _unknown_row(row, "unsupported construct")
    c = row.get("components", {})
    if not c.get("clock"):
        return _unknown_row(row, "no explicit clocking event; inferred clock is not assumed")
    if any(isinstance(c.get(k), dict) and c[k].get("truncated") for k in ("clock", "disable")):
        return _unknown_row(row, "clock or disable text truncated; timing not decidable")
    op = c.get("implication")
    result = dict(status="determined", kind=kind, name=row.get("name", ""), spans=_spans(row),
                  sampling=dict(region="preponed_sampled_values",
                                postNbaExpectationCheckedBySameEdgeSample=False),
                  disable=None)
    if c.get("disable"):
        result["disable"] = dict(mechanism="disable_iff", equivalentToSynchronousReset=False)
    if op is None:
        result["relation"] = None
        result["note"] = "no implication; per-edge evaluation relative to the clocking event"
        return result
    if op not in OFFSETS:
        return _unknown_row(row, "unsupported implication operator " + op)
    temporal = c.get("temporal", [])
    if len(temporal) >= TEMPORAL_LIMIT:
        return _unknown_row(row, "temporal span list is truncated; antecedent shape not decidable")
    ante = c.get("antecedent")
    if not ante or not c.get("consequent"):
        return _unknown_row(row, "antecedent or consequent span missing")
    if c["consequent"].get("truncated"):
        return _unknown_row(row, "consequent text truncated; shape not decidable")
    in_ante = [t for t in temporal if t["kind"] in SEQUENCE_KINDS and _inside(t["span"], ante["span"])]
    if ante.get("truncated"):
        return _unknown_row(row, "antecedent text truncated; shape not decidable")
    if in_ante:
        shape, anchor = "sequence", "antecedent_sequence_end"
    else:
        shape, anchor = "single_cycle_syntax", "antecedent_sample_edge"
        if IDENT.fullmatch(ante["text"].strip()):
            result["note"] = "bare identifier: a named sequence reference is not resolved"
    result["relation"] = dict(operator=op, antecedentShape=shape, base=anchor,
                              consequentEdgeOffset=OFFSETS[op],
                              consequentEdge="same_edge_as_base" if OFFSETS[op] == 0 else "next_edge_after_base")
    return result


# --- result evaluation (docs/59 9.3) ---
KINDS = ("assert", "assume", "cover")
COUNTS = ("attemptCount", "nonvacuousPassCount", "vacuousCount", "failCount", "disabledCount", "pendingCount")


def _unknown(reason, **extra):
    return dict(status="unknown", reason=reason, **extra)


TOOL_SEMANTICS_FIELDS = ("vacuousCount", "disabledCount", "pendingCount")
TOOL_SEMANTICS_RULES = ("included_in_attemptCount", "excluded_from_attemptCount", "unspecified")
# Intentionally empty: how a concrete tool counts is not stated by docs/59, so no tool is pre-registered.
TOOL_SEMANTICS = {}


def validate_tool_semantics(entry):
    """Check one toolSemanticsRef definition: how the tool counts vacuous/disabled/pending attempts."""
    if not isinstance(entry, dict):
        return ["entry must be an object"]
    errors = []
    for key in ("ref", "tool", "toolVersion"):
        if not isinstance(entry.get(key), str) or not entry[key]:
            errors.append(key + " must be a non-empty string")
    counting = entry.get("counting")
    if not isinstance(counting, dict) or set(counting) != set(TOOL_SEMANTICS_FIELDS):
        errors.append("counting must define exactly " + ", ".join(TOOL_SEMANTICS_FIELDS))
    else:
        errors += [k + ": must be one of " + "/".join(TOOL_SEMANTICS_RULES)
                   for k, v in counting.items() if v not in TOOL_SEMANTICS_RULES]
    extra = set(entry) - {"ref", "tool", "toolVersion", "counting"}
    if extra:
        errors.append("unknown fields: " + ", ".join(sorted(extra)))
    return errors


def resolve_tool_semantics(ref, registry=None):
    """Return the registered, valid definition for a toolSemanticsRef, else None (unresolved)."""
    entry = (TOOL_SEMANTICS if registry is None else registry).get(ref) if isinstance(ref, str) else None
    if entry is None or validate_tool_semantics(entry) or entry["ref"] != ref:
        return None
    return entry


def partition_attempt_summaries(summaries):
    """Group summaries by (profileId, snapshot, toolSemanticsRef). Groups are never summed or merged:
    counts from different profiles, versions or counting rules are not comparable."""
    groups = {}
    for s in summaries:
        key = (s.get("profileId"), s.get("snapshot"), s.get("toolSemanticsRef"))
        groups.setdefault(key, []).append(s)
    return groups


def evaluate_assertion(instance, summary=None, snapshot=None, profile=None, tool_semantics=None):
    """Classify one AssertionInstance with its AttemptSummary. Returns status plus separate flags.
    tool_semantics: expected toolSemanticsRef; a summary counted under another rule is not interpreted."""
    kind = instance.get("kind")
    base = dict(instanceRef=instance.get("instanceRef"), kind=kind, autoPass=False)
    if kind not in KINDS:
        return dict(base, **_unknown("unsupported_kind"))
    if summary is None:
        return dict(base, status="not_run", reason="no_attempt_summary")
    if summary.get("demo") is True or summary.get("status") == "not_run":
        return dict(base, status="not_run", reason="non_execution_evidence")
    if summary.get("assertionInstanceRef") != instance.get("instanceRef"):
        return dict(base, **_unknown("instance_mismatch"))
    if (snapshot is not None and summary.get("snapshot", summary.get("snapshotId")) != snapshot) or \
       (profile is not None and (summary.get("profileId") or instance.get("profileId")) != profile) or \
       (instance.get("profileId") and summary.get("profileId") and instance["profileId"] != summary["profileId"]):
        return dict(base, **_unknown("snapshot_or_profile_mismatch"))
    if tool_semantics is not None and summary.get("toolSemanticsRef") != tool_semantics:
        return dict(base, **_unknown("tool_semantics_mismatch"))
    counts = {k: summary.get(k) for k in COUNTS}
    flags = dict(counts=counts, unknownCounts=[k for k, v in counts.items() if v is None])
    if any(v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < 0) for v in counts.values()):
        return dict(base, **_unknown("invalid_count"), **flags)
    attempts, good, vac, fail, dis, pend = (counts[k] for k in COUNTS)
    if kind == "assume":
        # constraint: never reported as an assert pass/fail result
        if fail is None:
            return dict(base, **_unknown("statistics_unknown"), **flags)
        return dict(base, status="constraint_violated" if fail else "constraint_checked", **flags)
    if kind == "cover":
        if fail:
            return dict(base, **_unknown("cover_fail_count_unexpected"), **flags)
        if good:
            return dict(base, status="covered", **flags)
        if good is None or pend is None:
            return dict(base, **_unknown("cover_statistics_unknown"), **flags)
        return dict(base, status="pending" if pend else "not_covered", **flags)
    # docs/59 9.3 lists these states as separate displays and gives no precedence between them:
    # when more than one holds, report unknown with every condition instead of picking one.
    conditions = []
    if fail:
        conditions.append("failed")
    if attempts == 0:
        conditions.append("attempt0")
    if pend:
        conditions.append("pending")
    if attempts and dis == attempts:
        conditions.append("disabled")
    if attempts and good == 0 and vac:
        conditions.append("vacuous_only")
    if len(conditions) > 1:
        return dict(base, **_unknown("status_precedence_unspecified"), conditions=conditions, **flags)
    if conditions == ["failed"] or conditions == ["attempt0"] or conditions == ["pending"]:
        return dict(base, status=conditions[0], **flags)
    if None in (attempts, good, vac, fail, dis, pend):
        return dict(base, **_unknown("statistics_unknown"), **flags)
    if conditions:
        return dict(base, status=conditions[0], **flags)
    if good == 0:
        return dict(base, **_unknown("counts_not_classifiable"), **flags)
    return dict(base, status="nonvacuous_pass", **flags)


NEEDS = ("antecedent", "observation", "completion")
RULE_PROVENANCE = ("ruleId", "source", "approvedBy")


def check_needs(counts):
    """Match the three checkpoint needs against one assertion's attempt counts.
    antecedent: some attempt reached a non-vacuous antecedent match (nonvacuous pass or fail);
    observation: at least one attempt was observed; completion: no attempt is pending.
    A need whose counts are unknown is "unknown", never satisfied."""
    attempts, good, fail, pend = (counts.get(k) for k in ("attemptCount", "nonvacuousPassCount", "failCount", "pendingCount"))

    def tri(ok, *vals):
        if ok is not None and ok:
            return "satisfied"
        return "unknown" if any(v is None for v in vals) else "unsatisfied"
    return dict(antecedent=tri(None if good is None or fail is None else (good + fail) > 0, good, fail),
                observation=tri(None if attempts is None else attempts > 0, attempts),
                completion=tri(None if pend is None else pend == 0, pend))


def validate_aggregation_rule(rule):
    """Provenance of an aggregation rule. The rule's content is not defined by docs/59, so only
    approval and origin are checked; a valid rule still cannot be applied (see evaluate_checkpoint)."""
    if not isinstance(rule, dict) or rule.get("approved") is not True:
        return ["not_approved"]
    return ["missing_" + k for k in RULE_PROVENANCE if not isinstance(rule.get(k), str) or not rule[k]]


def evaluate_checkpoint(checkpoint, results, aggregation_rule=None):
    """checkpoint: {id, needs:{antecedent,observation,completion}, remainingObligations:[...]}.
    results: outputs of evaluate_assertion. Needs are matched against the assertion evidence.
    No cross-assertion precedence is defined by docs/59, so several asserts are never merged."""
    needs = checkpoint.get("needs") or {}
    out = dict(checkpointId=checkpoint.get("id"), autoPass=False,
               remainingObligations=list(checkpoint.get("remainingObligations") or []))
    asserts = [r for r in results if r.get("kind") == "assert"]
    out["ignoredNonAssert"] = [r.get("instanceRef") for r in results if r.get("kind") != "assert"]
    if not asserts:
        return dict(out, **_unknown("no_assert_evidence"))
    missing = [k for k in NEEDS if not needs.get(k)]
    if missing:
        return dict(out, **_unknown("checkpoint_needs_undefined", missing=missing))
    per = [(r["instanceRef"], r["status"]) for r in asserts]
    if len(asserts) > 1:
        problems = validate_aggregation_rule(aggregation_rule)
        if problems:
            return dict(out, **_unknown("aggregation_rule_not_approved", problems=problems), perAssertion=per)
        return dict(out, **_unknown("aggregation_rule_content_undefined"), perAssertion=per)
    r = asserts[0]
    if "counts" not in r:
        return dict(out, **_unknown("need_evidence_unknown"), perAssertion=per, needChecks=None)
    checks = check_needs(r["counts"])
    out.update(perAssertion=per, needChecks=checks)
    if r["status"] != "nonvacuous_pass":
        return dict(out, status=r["status"])
    if any(v == "unknown" for v in checks.values()):
        return dict(out, **_unknown("need_evidence_unknown"))
    if any(v != "satisfied" for v in checks.values()):
        return dict(out, status="unmet_needs", unmet=[k for k, v in checks.items() if v != "satisfied"])
    return dict(out, status="partial" if out["remainingObligations"] else "supported")
