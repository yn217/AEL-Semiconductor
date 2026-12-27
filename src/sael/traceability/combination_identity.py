"""Candidate M2 canonical identities (docs/combination-identity-review-contract.md).

Call only after catalog, observable, scope and reference validation. A missing
key means manual duplicate review is required. Keys never authorize merging.
"""
import hashlib
import json
import re


def canonical(value):
    def check(item):
        if isinstance(item, str):
            item.encode("utf-8", errors="strict")
        elif type(item) is int:
            if not 0 <= item <= 2**53 - 1:
                raise ValueError("Invalid canonical integer")
        elif isinstance(item, list):
            for child in item:
                check(child)
        elif item is not None and type(item) is not bool:
            raise ValueError("Invalid canonical value")
    check(value)
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def sorted_set(items):
    values = {canonical(item).encode("utf-8"): item for item in items}
    return [values[key] for key in sorted(values)]


def decision_canonical(table_id, profile_id, selections, axis_ids):
    valid_id = lambda value: isinstance(value, str) and re.fullmatch(r"[A-Z][A-Z0-9_-]*", value)
    if (len(set(axis_ids)) != len(axis_ids) or set(selections) != set(axis_ids)
            or not all(valid_id(x) for x in [table_id, *axis_ids, *selections.values()])
            or not isinstance(profile_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", profile_id)):
        raise ValueError("Invalid decision identity")
    return canonical([table_id, profile_id, [[axis, selections[axis]] for axis in sorted(axis_ids)]])


def interaction_canonical(record, operations, resources):
    """Return None outside the explicitly supported two-occurrence subset."""
    indexes = {}
    def unique(rows, key, value):
        # Keep the collection alive alongside its index. Duplicate IDs stay
        # unresolved even when the duplicate records have identical values.
        cache_key = (id(rows), key)
        if cache_key not in indexes:
            by_id = {}
            for row in rows:
                identifier = row[key]
                by_id[identifier] = None if identifier in by_id else row
            indexes[cache_key] = rows, by_id
        return indexes[cache_key][1].get(value)

    try:
        occurrences, relations, steps = record["occurrences"], record["relations"], record["steps"]
        if len(occurrences) != 2 or len(relations) != 1:
            return None
        relation, domain = relations[0], record["domainRef"]
        kind = relation["kind"]
        if kind not in ("same_edge", "before") or relation["domainRef"] != domain:
            return None
        left = unique(occurrences, "id", relation["from"])
        right = unique(occurrences, "id", relation["to"])
        if not left or not right or left is right:
            return None
        if (len({s["edge"] for s in steps}) != len(steps) or len({s["id"] for s in steps}) != len(steps)
                or any(s["domainRef"] != domain or type(s["edge"]) is not int
                       or not 0 <= s["edge"] <= 2**53 - 1 for s in steps)):
            return None
        step = lambda occurrence: unique(steps, "id", occurrence["stepRef"])
        if not step(left) or not step(right):
            return None
        delta = step(right)["edge"] - step(left)["edge"]
        low, high = relation["minOffset"], relation["maxOffset"]
        if type(low) is not int or type(high) is not int or not 0 <= low <= high <= 2**53 - 1:
            return None
        if (kind == "same_edge" and (delta != 0 or low != 0 or high != 0)
                or kind == "before" and not 1 <= low <= delta <= high):
            return None
        bindings = {}
        for binding in record["resourceBindings"]:
            label = binding["label"]
            resource = unique(resources, "id", binding["resourceRef"])
            if label in bindings or not resource or resource["profileId"] != record["profileId"] or resource["domainRef"] != domain:
                return None
            axes, coords = resource["identityAxes"], binding["coordinates"]
            if (len({a["id"] for a in axes}) != len(axes) or set(coords) != {a["id"] for a in axes}
                    or any(coords[a["id"]] not in a["values"] for a in axes)):
                return None
            bindings[label] = [binding["resourceRef"], sorted_set([[a["id"], coords[a["id"]]] for a in axes])]
        for rel in record["resourceRelations"]:
            a, b = bindings[rel["leftLabel"]], bindings[rel["rightLabel"]]
            if rel["kind"] not in ("same", "distinct") or (a == b) != (rel["kind"] == "same"):
                return None
        for occurrence in occurrences:
            operation = unique(operations, "id", occurrence["operationId"])
            phase = operation and unique(operation["phases"], "id", occurrence["phaseId"])
            if (not operation or operation["profileId"] != record["profileId"] or not phase
                    or phase["domainRef"] != domain or any(label not in bindings
                    or bindings[label][0] not in operation["resourceRefs"] for label in occurrence["resourceLabels"])):
                return None
        location = lambda v: [v["componentRef"], v["instancePath"], v["symbol"]]
        if any(c["domainRef"] != domain or c["phase"] != "pre" for c in record["initialConditions"]):
            return None
        conditions = sorted_set([[location(c["observable"]), c["domainRef"], c["predicateText"]]
                                 for c in record["initialConditions"]])
        step_list = [[s["edge"], s["domainRef"], sorted_set([
            [location(t["observable"]), t["phase"], [t["value"]["type"], t["value"]["value"]]]
            for t in s["stimuli"]])] for s in sorted(steps, key=lambda s: s["edge"])]
        if any(not unique(steps, "id", e["stepRef"]) for e in record["expectations"]):
            return None
        points = sorted_set([[unique(steps, "id", e["stepRef"])["edge"], location(e["observable"]), e["phase"]]
                             for e in record["expectations"]])

        def candidate(order):
            labels, items = {}, []
            for occurrence in order:
                label = occurrence["transactionLabel"]
                if label not in labels:
                    labels[label] = len(labels)
                items.append([occurrence["operationId"], occurrence["phaseId"], step(occurrence)["edge"],
                              labels[label], sorted_set([bindings[x] for x in occurrence["resourceLabels"]])])
            return canonical(["ICKEY-1", record["profileId"], record["componentRef"], record["instancePath"],
                              domain, items, [kind, low, high], conditions, step_list, points])

        first = candidate([left, right])
        return first if kind == "before" else min(first, candidate([right, left]), key=lambda s: s.encode("utf-8"))
    except (KeyError, TypeError, ValueError, UnicodeError):
        return None


def identity_key(serialized, *, interaction=False):
    if serialized is None:
        return None
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    return "ICKEY-1:" + digest if interaction else "DC-" + digest.upper()
