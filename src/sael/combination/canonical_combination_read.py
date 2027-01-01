"""Snapshot-local indexes over canonical M2 records."""
from collections import defaultdict

from decision_table import DecisionTablePreview
from interaction_preview import InteractionIndexes
from model_loader import digest


def records(model, kind):
    return {r["id"]: r for r in getattr(model, "by_kind", {}).get(kind, ())
            if r["profileId"] == model.profile and r["lifecycle"] != "deprecated"}


def specification_anchors(model, candidates=None):
    """Only resolved anchors of specification artifacts can justify expectations."""
    return {key for key in (model.resolved if candidates is None else candidates)
            if key in model.resolved and (anchor := model.records.get(key, {})).get("kind") == "Anchor"
            and model.records.get(anchor.get("artifact"), {}).get("artifactKind") == "spec"}


def table(model, table_id):
    record = records(model, "DecisionTable").get(table_id)
    if record is None:
        return None
    review = model.reviews.get(table_id, {})
    approved = record["lifecycle"] == "approved" and review.get("decision") == "approved"
    refs = {a for rule in record["rules"] for key in ("sourceAnchorRefs", "priorityAnchorRefs")
            for a in rule[key]}
    refs.update(a for rule in record["rules"] for value in rule["expectations"].values()
                for a in value["sourceAnchorRefs"])
    spec_anchors = specification_anchors(model, refs)
    # Each output has its own specification basis. An unresolved anchor on
    # one output must not invalidate a separately grounded output in the rule.
    verified = sorted((r["id"], output) for r in record["rules"]
                      if approved and r["sourceAnchorRefs"]
                      and all(a in spec_anchors for a in r["sourceAnchorRefs"])
                      for output, value in r["expectations"].items()
                      if value["sourceAnchorRefs"] and all(a in spec_anchors for a in value["sourceAnchorRefs"]))
    # An unconfirmed priority basis cannot resolve a conflict. It does not
    # invalidate an independently grounded rule expectation.
    rules = [dict(rule, priorityAnchorRefs=rule['priorityAnchorRefs']
                  if all(a in spec_anchors for a in rule['priorityAnchorRefs']) else [])
             for rule in record['rules']]
    evaluation = dict(record, rules=rules)
    return record, DecisionTablePreview(evaluation, verified_rule_outputs=verified), digest([record, verified, review, rules])


def interactions(model):
    operations = records(model, "OperationDefinition")
    cases = records(model, "InteractionCase")
    if not operations and not cases:
        return None
    from interaction_cases import validate_interaction
    pairs = defaultdict(set)
    for case in cases.values():
        validate_interaction(case, operations)
        occurrences = {o["id"]: o for o in case["occurrences"]}
        for relation in case["relations"]:
            left, right = (occurrences[relation[k]]["operationId"] for k in ("from", "to"))
            if relation["kind"] == "same_edge":
                left, right = sorted((left, right))
            pairs[(relation["kind"], left, right)].add(case["id"])
    pairs = {k: tuple(sorted(v)) for k, v in pairs.items()}
    generation = digest([operations, cases, model.snapshot_id])
    return dict(operations=operations, cases=list(cases.values()), canonical=True), cases, pairs, generation, InteractionIndexes(
        cases, operations, pairs)


def gap_codes(case, resolved):
    """Classify explicit specification gaps without deriving expectations from RTL."""
    if not case["expectations"]:
        return ["no_expectation"]
    codes, literals = set(), {}
    for item in case["expectations"]:
        value = item["expectation"]
        if value["kind"] == "undefined":
            codes.add("undefined")
        elif value["kind"] == "unknown":
            codes.add("unknown")
        if not value["sourceAnchorRefs"] or any(a not in resolved for a in value["sourceAnchorRefs"]):
            codes.add("basis_unconfirmed")
        if value["kind"] == "literal":
            from model_loader import digest
            point = (item["stepRef"], item["phase"], digest(item["observable"]))
            literals.setdefault(point, set()).add(digest(value["value"]))
    if any(len(values) > 1 for values in literals.values()):
        codes.add("conflict")
    return sorted(codes)
