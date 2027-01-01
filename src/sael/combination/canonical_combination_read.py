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


def decision_source_basis(model, record):
    """Keep retrieved specification, RTL context and missing anchors distinct."""
    result = {}
    for rule in record['rules']:
        for output, value in rule['expectations'].items():
            groups = dict(specification=[], ruleSpecification=[], rtl=[], unresolved=[], other=[])
            for key in sorted(set(rule['sourceAnchorRefs']) | set(value['sourceAnchorRefs'])):
                anchor = model.records.get(key, {})
                artifact = model.records.get(anchor.get('artifact'), {})
                if key not in model.resolved or anchor.get('kind') != 'Anchor':
                    group = 'unresolved'
                else:
                    group = {'spec': 'specification', 'rtl': 'rtl'}.get(artifact.get('artifactKind'), 'other')
                    if group == 'specification' and key not in value['sourceAnchorRefs']:
                        group = 'ruleSpecification'
                groups[group].append(key)
            result[rule['id'], output] = groups
    return result


def decision_output_links(model, record, verified):
    """Follow explicit output anchors through requirements and checkpoints.

    A shared specification anchor scopes the requirement association. Only an
    approved, valid verification trace and its matching checkpoint can supply
    obligation or execution references. No RTL value supplies an expectation.
    """
    from model_loader import profiles
    wanted = set(verified)
    anchors = {(rule['id'], output): set(value['sourceAnchorRefs'])
               for rule in record['rules'] for output, value in rule['expectations'].items()
               if (rule['id'], output) in wanted}
    if not anchors:
        return {}
    needed = set().union(*anchors.values())
    owners = defaultdict(set)
    for req in model.by_kind.get('Requirement', ()):
        if req.get('lifecycle') == 'deprecated' or model.profile not in profiles(req):
            continue
        for anchor in needed.intersection(req.get('sourceAnchors', ())):
            owners[anchor].add(req['id'])
    requirements = set().union(*owners.values()) if owners else set()
    keys_by_requirement = defaultdict(set)
    for key, refs in anchors.items():
        for anchor in refs:
            for req in owners[anchor]:
                keys_by_requirement[req].add(key)
    obligations = {}
    for ob in model.by_kind.get('VerificationObligation', ()):
        if (ob.get('requirementId') in requirements and ob.get('profileId') == model.profile
                and ob.get('lifecycle') != 'deprecated' and ob.get('applicability') == 'applicable'):
            obligations[ob['id']] = ob['requirementId']
    patterns = {}
    for pattern in model.by_kind.get('VerificationPattern', ()):
        if pattern.get('lifecycle') == 'deprecated' or model.profile not in profiles(pattern):
            continue
        patterns[pattern['id']] = pattern
    results = defaultdict(set)
    for run in model.by_kind.get('EvidenceRun', ()):
        if (run.get('profileId') != model.profile or run.get('lifecycle') == 'deprecated'
                or run.get('provenance') == 'synthetic' or model.runs.get(run['id']) != 'current'):
            continue
        for result in run['results']:
            if result['status'] in ('pass', 'fail', 'inconclusive'):
                results[result['patternId'], result['checkpointId']].add(run['id'])
    links = defaultdict(lambda: dict(obligationRefs=set(), traceRefs=set(), evidenceRefs=set()))
    for trace in model.by_kind.get('Trace', ()):
        req, target = trace['from']['id'], trace['to']
        if (req not in requirements or trace['relation'] != 'verified_by'
                or trace['id'] not in model.valid_traces or trace.get('lifecycle') == 'deprecated'
                or model.profile not in trace['scope']
                or model.reviews.get(trace['id'], {}).get('decision') != 'approved'):
            continue
        pattern = patterns.get(target['id'])
        if not pattern or req not in pattern.get('requirements', ()):
            continue
        for checkpoint in pattern['expected']:
            if target.get('fieldId') and target['fieldId'] != checkpoint['id']:
                continue
            obs = {oid for oid in checkpoint['obligationRefs'] if obligations.get(oid) == req}
            if not obs:
                continue
            for key in keys_by_requirement[req]:
                link = links[key]
                link['obligationRefs'].update(obs)
                link['traceRefs'].add(trace['id'])
                link['evidenceRefs'].update(results[pattern['id'], checkpoint['id']])
    return {key: {kind: sorted(ids) for kind, ids in refs.items()} for key, refs in links.items()}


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
    links = decision_output_links(model, record, verified)
    basis = decision_source_basis(model, record)
    return record, DecisionTablePreview(evaluation, verified_rule_outputs=verified, output_links=links,
                                        source_basis=basis), digest(
        [record, verified, review, rules, sorted((list(key), refs) for key, refs in links.items()),
         sorted((list(key), refs) for key, refs in basis.items())])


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
