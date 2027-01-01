"""Bounded decision-table preview for the proposed combination contract.

This evaluator does not establish review authority, reachability or execution
evidence. The caller must supply independently verified rule IDs.
"""
from math import prod
from combination_identity import canonical, identity_key


def _unique(rows, label):
    result = {}
    for row in rows:
        key = row["id"]
        if key in result:
            raise ValueError(f"Duplicate {label}: {key}")
        result[key] = row
    return result


def case_id(table_id, profile_id, selections):
    pairs = sorted(selections.items())
    return identity_key(canonical([table_id, profile_id, [list(pair) for pair in pairs]]))


def _value(expectation):
    kind = expectation["kind"]
    if kind == "literal":
        value = expectation["value"]
        return kind, value["type"], value["value"]
    if kind == "expression":
        return kind, expectation["text"]
    return kind,


def _resolve(candidates):
    if not candidates:
        return "unknown", []
    rules = [rule for rule, _ in candidates]
    values = [value for _, value in candidates]
    if len({_value(value) for value in values}) > 1:
        if all(rule.get("priority") is not None and rule.get("priorityAnchorRefs") for rule in rules):
            highest = max(rule["priority"] for rule in rules)
            winners = [value for rule, value in candidates if rule["priority"] == highest]
            if len(winners) == 1:
                values = winners
            elif len({_value(value) for value in winners}) > 1:
                return "conflict", winners
        if len({_value(value) for value in values}) > 1:
            kinds = {value["kind"] for value in values}
            # A literal expected value contradicted by another approved expectation is a conflict (DT-02);
            # other differences among expressions, holds, don't-cares and unconfirmed expectations need review.
            return ("conflict" if "literal" in kinds else "needs_review"), values
    kind = values[0]["kind"]
    merged = dict(values[0])
    merged["sourceAnchorRefs"] = sorted({anchor for value in values for anchor in value["sourceAnchorRefs"]})
    # Equal values can carry different reasons or search scopes.
    if len(values) > 1 and kind in ("unknown", "undefined"):
        merged["candidateReasons"] = [dict(ruleId=rule["id"], reason=value.get("reason"),
            sourceAnchorRefs=list(value["sourceAnchorRefs"])) for rule, value in candidates if value in values]
    return ("undefined" if kind == "undefined" else "unknown" if kind == "unknown" else "defined"), [merged]


def _effective_candidates(candidates):
    """Exclude superseded rules from the selected output's verification links."""
    if len({_value(value) for _, value in candidates}) <= 1:
        return candidates
    if all(rule.get("priority") is not None and rule.get("priorityAnchorRefs") for rule, _ in candidates):
        highest = max(rule["priority"] for rule, _ in candidates)
        winners = [(rule, value) for rule, value in candidates if rule["priority"] == highest]
        if len(winners) == 1:
            return winners
    return candidates


GAP_KINDS = {"undefined": "spec_missing", "unknown": "evidence_unconfirmed",
             "needs_review": "evidence_unconfirmed", "conflict": "conflict", "defined": None}


def verification_state(refs):
    """Classify one output's verification links (DT-03 unassigned, DT-04 unlinked, DT-05 not run)."""
    if not refs["obligationRefs"]:
        return "unassigned"
    if not refs["traceRefs"]:
        return "unlinked"
    if not refs["evidenceRefs"]:
        return "not_run"
    return "evidence_recorded"


def gap_kind(specification_state):
    """Classify a cell state as spec_missing / evidence_unconfirmed / conflict (None if defined)."""
    return GAP_KINDS[specification_state]


def ras_weight_table(candidates, table_id, profile_id, anchor_ref):
    """Decision table (weight x site x op) from RAS weight candidates; only `defined` ones get a rule.

    Missing/unknown combinations stay without a rule, so their cells read `unknown`; nothing is inferred.
    """
    if not isinstance(anchor_ref, str) or not anchor_ref:
        raise ValueError("anchor_ref required")
    weights = [c for c in candidates if c["axis"] == "weight"]
    axes = [dict(id=axis, partitions=[dict(id=v) for v in sorted({c[axis] for c in weights})])
            for axis in ("weight", "site", "op")]
    if not all(a["partitions"] for a in axes):
        raise ValueError("No weight candidates")
    rules = [dict(id=c["id"], selector={"weight": [c["weight"]], "site": [c["site"]], "op": [c["op"]]},
                  expectations=dict(outcome=dict(kind="literal", value=dict(type="string", value=c["expected"]),
                                                 sourceAnchorRefs=[anchor_ref])))
             for c in weights if c["definition"] == "defined"]
    return dict(id=table_id, profileId=profile_id, axes=axes, outputs=[dict(id="outcome")], rules=rules)


def split_candidate_rows(table_id, profile_id, split):
    """Register expression_split cells as unverified combination candidates.

    A cell with a computed value is only a candidate expectation; one without is unknown."""
    if split.get("status") != "split":
        return []
    if split.get("profileId") not in (None, profile_id):
        raise ValueError("Split profile does not match the candidate table profile")
    rows = []
    for cell in split["cells"]:
        known = cell["status"] == "value"
        rows.append(dict(id=case_id(table_id, profile_id, cell["selections"]), selections=cell["selections"],
                         specificationState="needs_review" if known else "unknown",
                         gapKind=gap_kind("needs_review" if known else "unknown"),
                         candidateValue=cell.get("value"), verified=False,
                         partitionId=split["partitionId"], inputDigest=split["inputDigest"],
                         ruleVersion=split["ruleVersion"], snapshotId=split.get("snapshotId"),
                         profileId=profile_id, phase=split["phase"], domain=split["domain"],
                         provenance=split["provenance"], diagnostics=cell["diagnostics"],
                         obligationRefs=[], traceRefs=[], evidenceRefs=[]))
    return rows


def partition_candidate_rows(table_id, profile_id, partition_set):
    """Register integer partitions as unverified combination candidates with unknown expectations.

    Rejects a partition set from an unsupported rule version; no expectation is inferred."""
    from integer_partitions import VERSION
    if not isinstance(partition_set, dict) or partition_set.get("version") != VERSION:
        raise ValueError("Unsupported partition rule version")
    axis = partition_set["axis"]
    return [dict(id=case_id(table_id, profile_id, {axis: part["id"]}), selections={axis: part["id"]},
                 lower=part["lower"], upper=part["upper"], scopeDigest=partition_set["scopeDigest"],
                 ruleVersion=partition_set["version"], profileId=profile_id,
                 specificationState="unknown", gapKind=gap_kind("unknown"), candidateValue=None,
                 verified=False, obligationRefs=[], traceRefs=[], evidenceRefs=[])
            for part in partition_set["partitions"]]


def interface_candidate_rows(table_id, profile_id, items):
    """Register explored interface-contract candidates as unverified combination rows.

    Only unexplored/registered candidates are registered; unknown and not-applicable ones are
    skipped. Returns (rows, registrations) where registrations maps candidate id -> row id."""
    rows, registrations = [], {}
    for item in items:
        if item["status"] not in ("unexplored", "registered"):
            continue
        selections = {"channel": item["channelId"], "category": item["category"], "variant": item["variant"]}
        row_id = case_id(table_id, profile_id, selections)
        rows.append(dict(id=row_id, selections=selections, candidateId=item["id"],
                         profileId=item["profile"], snapshot=item["snapshot"],
                         sourceAnchors=item["sourceAnchors"], reviewState=item["reviewState"],
                         specificationState="unknown", gapKind=gap_kind("unknown"),
                         candidateValue=None, verified=False,
                         obligationRefs=[], traceRefs=[], evidenceRefs=[]))
        registrations[item["id"]] = row_id
    return rows, registrations


def memory_candidate_rows(table_id, profile_id, cells):
    """Register memory exploration cells as unverified combination rows.

    Only unexplored and stale cells are registered; explored, unknown and not-applicable ones are
    skipped. Returns (rows, registrations) where registrations maps cell id -> row id."""
    rows, registrations = [], {}
    for cell in cells:
        if cell["status"] not in ("unexplored", "stale"):
            continue
        selections = {"memoryCategory": cell["category"], "memorySnapshot": cell["snapshot"],
                      "memoryInstance": cell["instanceScope"]}
        row_id = case_id(table_id, profile_id, selections)
        rows.append(dict(id=row_id, selections=selections, candidateId=cell["id"],
                         profileId=cell["profile"], snapshot=cell["snapshot"], instanceScope=cell["instanceScope"],
                         sourceAnchors=cell["sourceAnchorRefs"], reviewState=cell["reviewState"],
                         specificationState="unknown", gapKind=gap_kind("unknown"),
                         candidateValue=None, verified=False,
                         obligationRefs=list(cell["obligationRefs"]), division=cell["division"],
                         traceRefs=[], evidenceRefs=[]))
        registrations[cell["id"]] = row_id
    return rows, registrations


def interrupt_candidate_rows(table_id, profile_id, plan_rows):
    """Register interrupt exploration candidates (interrupt_exploration.build_plan rows) as unverified rows.

    Unexplored, stale_evidence and unknown (undetermined) candidates are registered; explored, excluded
    and not-applicable ones are skipped. Returns (rows, registrations) with candidate id -> row id."""
    rows, registrations = [], {}
    for item in plan_rows:
        if item["explorationState"] not in ("unexplored", "stale_evidence", "unknown"):
            continue
        selections = {"interruptFamily": item["family"], "interruptSources": "+".join(item["sourceRefs"])}
        row_id = case_id(table_id, profile_id, selections)
        rows.append(dict(id=row_id, selections=selections, candidateId=item["id"],
                         specificationState="unknown", gapKind=gap_kind("unknown"),
                         applicability=item["applicability"], reachability=item["reachability"],
                         candidateValue=None, verified=False,
                         obligationRefs=[], traceRefs=[], evidenceRefs=[]))
        registrations[item["id"]] = row_id
    return rows, registrations


def power_candidate_rows(table_id, profile_id, candidates):
    """Register power exploration candidates (power_exploration.register()["candidates"]) as unverified rows.

    Only unexplored and stale candidates are registered; explored, unknown and not_applicable
    ones are skipped. Returns (rows, registrations) with candidate id -> row id."""
    rows, registrations = [], {}
    for item in candidates:
        if item["status"] not in ("unexplored", "stale"):
            continue
        selections = {"powerDomain": item["domainId"], "powerCategory": item["category"],
                      "powerRefs": "+".join(item["refs"])}
        row_id = case_id(table_id, profile_id, selections)
        rows.append(dict(id=row_id, selections=selections, candidateId=item["id"],
                         specificationState="unknown", gapKind=gap_kind("unknown"),
                         candidateValue=None, verified=False,
                         obligationRefs=[], traceRefs=[], evidenceRefs=[]))
        registrations[item["id"]] = row_id
    return rows, registrations


def ordering_candidate_rows(table_id, profile_id, snapshot, candidates):
    """Register transaction-ordering candidates (transaction_ordering.register_candidates()) as unverified rows.

    Unknown (unprocessed) and unexplored conditions are registered, as are conditions registered under
    another profile or snapshot (stale), including not_applicable ones. Explored and not_applicable
    conditions of the current profile and snapshot are skipped.
    Returns (rows, registrations) with candidate id -> row id."""
    rows, registrations = [], {}
    for item in candidates:
        stale = item["profileId"] != profile_id or item["snapshot"] != snapshot
        if not stale and (item["applicability"] == "not_applicable" or (
                item["applicability"] == "applicable" and item["progress"] == "explored")):
            continue
        selections = {"orderingContract": item["contractId"], "orderingCategory": item["category"],
                      "orderingCase": item["case"]}
        row_id = case_id(table_id, profile_id, selections)
        rows.append(dict(id=row_id, selections=selections, candidateId=item["id"],
                         profileId=item["profileId"], snapshot=item["snapshot"],
                         instanceScope=item["instanceScope"], sourceAnchors=list(item["sourceAnchors"]),
                         approvalState=item["approvalState"],
                         specificationState="unknown", gapKind=gap_kind("unknown"),
                         candidateValue=None, verified=False,
                         obligationRefs=[], traceRefs=[], evidenceRefs=[]))
        registrations[item["id"]] = row_id
    return rows, registrations


def arbitration_candidate_rows(table_id, profile_id, rows, kind="decision"):
    """Register arbitration_exploration.explore() rows of one kind as unverified rows.

    Only unexplored and stale rows are registered; explored, unknown and not_applicable ones are
    skipped. Returns (rows, registrations) with candidate id -> row id."""
    out, registrations = [], {}
    for item in rows:
        if item["kind"] != kind or item["state"] not in ("unexplored", "stale"):
            continue
        selections = {"arbitrationKind": kind, "arbitrationCandidate": item["id"]}
        row_id = case_id(table_id, profile_id, selections)
        out.append(dict(id=row_id, selections=selections, candidateId=item["id"],
                        dimensions=list(item["dimensions"]),
                        specificationState="unknown", gapKind=gap_kind("unknown"),
                        candidateValue=None, verified=False,
                        obligationRefs=[], traceRefs=[], evidenceRefs=[]))
        registrations[item["id"]] = row_id
    return out, registrations


def dft_candidate_rows(table_id, profile_id, result, families=None):
    """Register dft_contract_exploration.explore() candidates (docs/49 9.3) as unverified rows.

    Only unexplored and stale candidates are registered; unknown, explored and not_applicable ones are
    skipped. families limits the registration. Returns (rows, registrations) with candidate id -> row id."""
    out, registrations = [], {}
    for item in result["candidates"]:
        if item["status"] not in ("unexplored", "stale") or (families is not None and item["family"] not in families):
            continue
        selections = {"dftFamily": item["family"], "dftCandidate": item["id"]}
        row_id = case_id(table_id, profile_id, selections)
        out.append(dict(id=row_id, selections=selections, candidateId=item["id"], scope=dict(item["scope"]),
                        specificationState="unknown", gapKind=gap_kind("unknown"),
                        candidateValue=None, verified=False,
                        obligationRefs=[], traceRefs=[], evidenceRefs=[]))
        registrations[item["id"]] = row_id
    return out, registrations


def soc_candidate_rows(table_id, profile_id, rows):
    """Register SoC cross-IP candidates (soc_exploration.evaluate()["rows"]) as unverified rows.

    Only unexplored and stale candidates are registered; unknown, not_applicable and already
    reviewed ones are skipped. Returns (rows, registrations) with candidate id -> row id."""
    out, registrations = [], {}
    for item in rows:
        if item["state"] not in ("unexplored", "stale"):
            continue
        selections = {"socCategory": item["category"], "socIps": "+".join(item["ipRefs"]),
                      "socCandidate": item["candidateId"]}
        row_id = case_id(table_id, profile_id, selections)
        out.append(dict(id=row_id, selections=selections, candidateId=item["candidateId"],
                        specificationState="unknown", gapKind=gap_kind("unknown"),
                        candidateValue=None, verified=False,
                        obligationRefs=[], traceRefs=[], evidenceRefs=[]))
        registrations[item["candidateId"]] = row_id
    return out, registrations


def numeric_candidate_rows(table_id, profile_id, registered):
    """Register register_numeric_candidates()["registered"] entries as unverified rows.

    Only unexplored candidates are registered; out_of_scope ones are skipped. Returns (rows, registrations)
    with candidate id -> row id."""
    out, registrations = [], {}
    for item in registered:
        if item["explorationState"] != "unexplored":
            continue
        selections = {"numericKind": item["kind"], "numericCandidate": item["id"]}
        row_id = case_id(table_id, profile_id, selections)
        out.append(dict(id=row_id, selections=selections, candidateId=item["id"],
                        operands=list(item["operands"]), unknownChannels=list(item["unknownChannels"]),
                        specificationState="unknown", gapKind=gap_kind("unknown"),
                        candidateValue=None, verified=False,
                        obligationRefs=list(item["obligationRefs"]), traceRefs=[], evidenceRefs=[]))
        registrations[item["id"]] = row_id
    return out, registrations


def fsm_candidate_rows(table_id, profile_id, registered):
    """Register doc 41 s9.3 FSM candidates that are not yet explored as unverified rows.

    Only unexplored and stale candidates are registered. Returns (rows, registrations) with candidate id -> row id.
    """
    out, registrations = [], {}
    for item in registered:
        if item["explorationState"] not in ("unexplored", "stale"):
            continue
        selections = {"fsmKind": item["kind"], "fsmCandidate": item["id"]}
        row_id = case_id(table_id, profile_id, selections)
        out.append(dict(id=row_id, selections=selections, candidateId=item["id"],
                        unknownChannels=list(item["unknownChannels"]), checkUnits=[dict(u) for u in item["checkUnits"]],
                        specificationState="unknown", gapKind=gap_kind("unknown"),
                        candidateValue=None, verified=False,
                        obligationRefs=list(item["obligationRefs"]), traceRefs=[], evidenceRefs=[]))
        registrations[item["id"]] = row_id
    return out, registrations


def configuration_candidate_rows(table_id, profile_id, candidates):
    """Register 44 s9.3 configuration candidates (configuration_exploration.explore()) as unverified rows.

    Only unexplored and stale candidates are registered; explored and not_applicable ones are
    skipped. unknown legalStatus is kept as unknown, never turned into a legal row.
    Returns (rows, registrations) with candidate id -> row id."""
    out, registrations = [], {}
    for item in candidates:
        if item["explorationState"] not in ("unexplored", "stale"):
            continue
        selections = {"configurationKind": item["kind"], "configurationSubject": item["subjectRef"],
                      "configurationCandidate": item["id"]}
        row_id = case_id(table_id, profile_id, selections)
        out.append(dict(id=row_id, selections=selections, candidateId=item["id"],
                        legalStatus=item["legalStatus"],
                        specificationState="unknown", gapKind=gap_kind("unknown"),
                        candidateValue=None, verified=False,
                        obligationRefs=[], traceRefs=[], evidenceRefs=[]))
        registrations[item["id"]] = row_id
    return out, registrations


def ras_candidate_rows(table_id, profile_id, registered):
    """Register docs/46 s9.3 RAS candidates that are not yet explored, or whose expectation is unknown, as unverified rows.

    Explored and not_applicable candidates are skipped. Returns (rows, registrations) with candidate id -> row id.
    """
    out, registrations = [], {}
    for item in registered:
        if item["explorationState"] not in ("not_explored", "unknown"):
            continue
        selections = {"rasAxis": item["kind"], "rasCandidate": item["id"]}
        row_id = case_id(table_id, profile_id, selections)
        out.append(dict(id=row_id, selections=selections, candidateId=item["id"],
                        specificationState="unknown", gapKind=gap_kind("unknown"),
                        candidateValue=None, verified=False,
                        obligationRefs=list(item.get("obligationRefs", [])), traceRefs=[], evidenceRefs=[]))
        registrations[item["id"]] = row_id
    return out, registrations


def performance_candidate_rows(table_id, profile_id, registered):
    """Register docs/48 s9.3 performance candidates that still need exploration or confirmation as unverified rows.

    Explored-and-confirmed and not_applicable candidates are skipped. Returns (rows, registrations) with candidate id -> row id.
    """
    out, registrations = [], {}
    for item in registered:
        if item["explorationState"] == "not_applicable":
            continue
        if item["explorationState"] == "registered" and item.get("caseRegistration") == "registered":
            continue
        selections = {"performanceKind": item["kind"], "performanceCandidate": item["id"]}
        row_id = case_id(table_id, profile_id, selections)
        out.append(dict(id=row_id, selections=selections, candidateId=item["id"],
                        specificationState="unknown", gapKind=gap_kind("unknown"),
                        candidateValue=None, verified=False,
                        obligationRefs=list(item.get("obligationRefs", [])), traceRefs=[], evidenceRefs=[]))
        registrations[item["id"]] = row_id
    return out, registrations


class DecisionTablePreview:
    """Enumerate a finite table by ordinal without materializing its product."""
    def __init__(self, table, *, verified_rule_ids=(), verified_rule_outputs=(), output_links=None, source_basis=None):
        self.table = table
        self.axes = _unique(table["axes"], "axis")
        self.outputs = _unique(table["outputs"], "output")
        self.rules = _unique(table["rules"], "rule")
        if not self.axes or not self.outputs:
            raise ValueError("Axes and outputs must be nonempty")
        self.partitions = {key: _unique(axis["partitions"], "partition") for key, axis in self.axes.items()}
        if any(not values for values in self.partitions.values()):
            raise ValueError("Empty partition set")
        self.ordered = [(key, sorted(values)) for key, values in sorted(self.partitions.items())]
        self.total = prod(len(values) for _, values in self.ordered)
        if self.total >= 10 ** 128:
            raise ValueError("Decision space exceeds 128-digit ordinal limit")
        self.verified = frozenset(verified_rule_ids)
        if not self.verified <= self.rules.keys():
            raise ValueError("Unknown verified rule")
        self.verified_outputs = frozenset(verified_rule_outputs)
        self.source_basis = source_basis or {}
        if any(rule not in self.rules or output not in self.rules[rule]["expectations"]
               for rule, output in self.verified_outputs):
            raise ValueError("Unknown verified rule output")
        # The caller supplies only independently validated, snapshot-scoped links.
        self.output_links = {}
        for (rule, output), refs in (output_links or {}).items():
            if rule not in self.rules or output not in self.rules[rule]["expectations"]:
                raise ValueError("Unknown linked rule output")
            if not isinstance(refs, dict) or any(not isinstance(refs.get(k, []), list)
                    or not all(isinstance(v, str) and v for v in refs.get(k, []))
                    for k in ("obligationRefs", "traceRefs", "evidenceRefs")):
                raise ValueError("Invalid output links")
            self.output_links[rule, output] = refs
        self._selectors = []
        self._rule_buckets = {axis: {} for axis in self.axes}
        self._unconditional = []
        for rule in self.rules.values():
            selector = {}
            for axis, values in rule["selector"].items():
                if axis not in self.partitions or not values or not set(values) <= self.partitions[axis].keys():
                    raise ValueError("Invalid rule selector")
                selector[axis] = frozenset(values)
            if not rule["expectations"].keys() <= self.outputs.keys():
                raise ValueError("Unknown output")
            index = len(self._selectors)
            self._selectors.append((rule, selector))
            if not selector:
                self._unconditional.append(index)
                continue
            # Index each rule under its most selective axis, then check the
            # remaining predicates only for rules that can match this row.
            axis = min(selector, key=lambda key: (len(selector[key]) / len(self.partitions[key]), key))
            for value in selector[axis]:
                self._rule_buckets[axis].setdefault(value, []).append(index)

    def _matches(self, selection):
        indexes = list(self._unconditional)
        for axis, value in selection.items():
            indexes.extend(self._rule_buckets[axis].get(value, ()))
        for index in sorted(indexes):
            rule, selector = self._selectors[index]
            if all(selection[axis] in values for axis, values in selector.items()):
                yield rule

    @staticmethod
    def _selection(ordinal, ordered):
        selection = {}
        for axis, values in reversed(ordered):
            ordinal, digit = divmod(ordinal, len(values))
            selection[axis] = values[digit]
        return dict(sorted(selection.items()))

    def case_identity_at(self, ordinal):
        """Compute a case identity without evaluating rules or allocating cells."""
        if type(ordinal) is not int or not 0 <= ordinal < self.total:
            raise ValueError("Invalid case ordinal")
        selection = self._selection(ordinal, self.ordered)
        return case_id(self.table["id"], self.table["profileId"], selection)

    def cell_at(self, selections, output):
        """Evaluate one explicit cell without enumerating the decision space."""
        if (not isinstance(selections, dict) or set(selections) != set(self.partitions)
                or any(value not in self.partitions[axis] for axis, value in selections.items())
                or output not in self.outputs):
            raise ValueError("Invalid decision cell")
        key = case_id(self.table["id"], self.table["profileId"], selections)
        row = self._row(selections, self._matches(selections), key, only_output=output)
        return row["cells"][0]

    def _row(self, selection, rules, key, *, only_output=None):
        candidates_by_output = {}
        for rule in rules:
            if only_output is not None:
                if only_output in rule["expectations"]:
                    candidates_by_output.setdefault(only_output, []).append((rule, rule["expectations"][only_output]))
            else:
                for output, value in rule["expectations"].items():
                    candidates_by_output.setdefault(output, []).append((rule, value))
        cells = []
        for output in (self.outputs if only_output is None else (only_output,)):
            candidates = candidates_by_output.get(output, [])
            def verified(rule):
                return rule["id"] in self.verified or (rule["id"], output) in self.verified_outputs
            approved = [(rule, value) for rule, value in candidates if verified(rule)]
            state, values = _resolve(approved)
            if not approved and candidates:
                state, values = "needs_review", [value for _, value in candidates]
                if self.source_basis and not any(
                        self.source_basis.get((rule['id'], output), {}).get('specification')
                        for rule, _ in candidates):
                    state = 'unknown'
            # Conflicting proposals are useful for review, but cannot change
            # the specification state until their rules are approved.
            candidate_conflict = len(candidates) > 1 and state != "conflict" and _resolve(candidates)[0] == "conflict"
            refs = {key: sorted({ref for rule, _ in _effective_candidates(approved)
                    for ref in self.output_links.get((rule["id"], output), {}).get(key, [])})
                    for key in ("obligationRefs", "traceRefs", "evidenceRefs")}
            cells.append(dict(outputId=output, matchedRuleIds=[rule["id"] for rule, _ in candidates],
                              specificationState=state, gapKind=gap_kind(state), expectationCandidates=values,
                              candidateConflict=candidate_conflict,
                              unverifiedRuleIds=[rule["id"] for rule, _ in candidates if not verified(rule)],
                              candidateBasis=[dict(ruleId=rule["id"], value=value, reviewed=verified(rule),
                                  **({'sourceBasis': self.source_basis[rule['id'], output]}
                                     if (rule['id'], output) in self.source_basis else {}))
                                              for rule, value in candidates],
                              **refs, verificationState=verification_state(refs)))
        return dict(id=key, selections=selection, applicability="unknown", reachability="unknown",
                    stimulusLegality="unknown", cells=cells)

    def page(self, start=0, size=50, filters=None, gaps_only=False, search=""):
        if type(gaps_only) is not bool:
            raise ValueError("Invalid gap filter")
        if not isinstance(search, str) or len(search) > 128:
            raise ValueError("Invalid decision search")
        search = search.strip().casefold()
        if type(start) is not int or start < 0 or type(size) is not int or not 1 <= size <= 100:
            raise ValueError("Invalid decision page")
        filters = {} if filters is None else filters
        if (not isinstance(filters, dict) or any(axis not in self.partitions or
                not isinstance(value, str) or value not in self.partitions[axis]
                for axis, value in filters.items())):
            raise ValueError("Invalid decision filter")
        ordered = [(axis, [filters[axis]] if axis in filters else values) for axis, values in self.ordered]
        total = prod(len(values) for _, values in ordered)
        if start > total:
            raise ValueError("Decision page start exceeds filtered total")
        rows = []
        bounded = bool(search or gaps_only)
        cursor = start
        while cursor < min(total, start + (1000 if bounded else size)) and len(rows) < size:
            selection = self._selection(cursor, ordered)
            cursor += 1
            rules = list(self._matches(selection))
            key = None
            if search:
                # Avoid allocating output cells for rows rejected by the search.
                labels = (*selection.keys(), *selection.values(), *self.outputs,
                          *(rule["id"] for rule in rules if rule["expectations"]))
                if not any(search in label.casefold() for label in labels):
                    key = case_id(self.table["id"], self.table["profileId"], selection)
                    if search not in key.casefold():
                        continue
            key = key or case_id(self.table["id"], self.table["profileId"], selection)
            row = self._row(selection, rules, key)
            if not gaps_only or any(cell["specificationState"] != "defined" for cell in row["cells"]):
                rows.append(row)
        if bounded:
            return dict(totalAll=str(self.total), total=str(total), start=str(start), rows=rows, scanned=cursor-start,
                        next=str(cursor) if cursor < total else None,
                        status="preview", constraintsEvaluated=False)
        return dict(totalAll=str(self.total), total=str(total), start=str(start), rows=rows,
                    next=str(start + size) if start + size < total else None,
                    status="preview", constraintsEvaluated=False)
