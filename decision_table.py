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
            # The M2 contract requires a unique highest-priority rule when
            # resolving conflicting values. Ties remain for review.
            if len(winners) == 1:
                values = winners
        if len({_value(value) for value in values}) > 1:
            kinds = {value["kind"] for value in values}
            return ("conflict" if kinds == {"literal"} else "needs_review"), values
    kind = values[0]["kind"]
    merged = dict(values[0])
    merged["sourceAnchorRefs"] = sorted({anchor for value in values for anchor in value["sourceAnchorRefs"]})
    return ("undefined" if kind == "undefined" else "unknown" if kind == "unknown" else "defined"), [merged]


class DecisionTablePreview:
    """Enumerate a finite table by ordinal without materializing its product."""
    def __init__(self, table, *, verified_rule_ids=()):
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

    def page(self, start=0, size=50, filters=None, gaps_only=False, search=""):
        if type(gaps_only) is not bool:
            raise ValueError("Invalid gap filter")
        if not isinstance(search, str) or len(search) > 128:
            raise ValueError("Invalid decision search")
        search = search.strip().casefold()
        if gaps_only or search:
            # Bound work even when the Cartesian space is huge and gaps are rare.
            if type(size) is not int or not 1 <= size <= 100 or type(start) is not int or start < 0:
                raise ValueError("Invalid decision page")
            cursor, rows, scanned = start, [], 0
            while scanned < 1000 and len(rows) < size:
                page = self.page(cursor, min(100, 1000 - scanned), filters)
                if not page["rows"]:
                    break
                for row in page["rows"]:
                    cursor += 1
                    scanned += 1
                    matches = not search or any(search in str(value).casefold() for value in (
                        row["id"], *row["selections"].keys(), *row["selections"].values(),
                        *(cell["outputId"] for cell in row["cells"]),
                        *(rule for cell in row["cells"] for rule in cell["matchedRuleIds"])))
                    if matches and (not gaps_only or any(
                            cell["specificationState"] != "defined" for cell in row["cells"])):
                        rows.append(row)
                    if len(rows) == size:
                        break
                if cursor >= int(page["total"]):
                    break
            return dict(total=page["total"], start=str(start), rows=rows, scanned=scanned,
                        next=str(cursor) if cursor < int(page["total"]) else None,
                        status="preview", constraintsEvaluated=False)
        if type(start) is not int or start < 0 or type(size) is not int or not 1 <= size <= 100:
            raise ValueError("Invalid decision page")
        filters = {} if filters is None else filters
        if (not isinstance(filters, dict) or any(axis not in self.partitions or
                not isinstance(value, str) or value not in self.partitions[axis]
                for axis, value in filters.items())):
            raise ValueError("Invalid decision filter")
        ordered = [(axis, [filters[axis]] if axis in filters else values) for axis, values in self.ordered]
        total = prod(len(values) for _, values in ordered)
        rows = []
        for ordinal in range(start, min(start + size, total)):
            index, selection = ordinal, {}
            for axis, values in reversed(ordered):
                index, digit = divmod(index, len(values))
                selection[axis] = values[digit]
            selection = dict(sorted(selection.items()))
            candidates_by_output = {}
            for rule in self._matches(selection):
                for output, value in rule["expectations"].items():
                    candidates_by_output.setdefault(output, []).append((rule, value))
            cells = []
            for output in self.outputs:
                candidates = candidates_by_output.get(output, [])
                approved = [(rule, value) for rule, value in candidates if rule["id"] in self.verified]
                state, values = _resolve(approved)
                if not approved and candidates:
                    state, values = "needs_review", [value for _, value in candidates]
                cells.append(dict(outputId=output, matchedRuleIds=[rule["id"] for rule, _ in candidates],
                                  specificationState=state, expectationCandidates=values,
                                  unverifiedRuleIds=[rule["id"] for rule, _ in candidates if rule["id"] not in self.verified],
                                  obligationRefs=[], traceRefs=[], evidenceRefs=[]))
            rows.append(dict(id=case_id(self.table["id"], self.table["profileId"], selection),
                             selections=selection, applicability="unknown", reachability="unknown",
                             stimulusLegality="unknown", cells=cells))
        return dict(total=str(total), start=str(start), rows=rows,
                    next=str(start + size) if start + size < total else None,
                    status="preview", constraintsEvaluated=False)
