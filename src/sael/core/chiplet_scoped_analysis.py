"""Scoped chiplet analysis. Endpoint observations are explicit, independently sourced facts."""
from . import chiplet_contract
from sael.source.chiplet_instance_loader_380 import load_chiplet_instances


def analyze_chiplet(records, *, snapshot, profile, endpoint_facts=None, runtime_facts=None):
    accepted, problems = load_chiplet_instances(records, snapshot=snapshot, profile=profile)
    by_id = {r["id"]: r for r in accepted}
    endpoints = endpoint_facts or {}
    runtime = runtime_facts or {}

    def scoped(table, key):
        value = table.get(key)
        if (not isinstance(value, dict) or value.get("snapshot") != snapshot or value.get("profile") != profile
                or not isinstance(value.get("sourceAnchors"), list)
                or not value["sourceAnchors"] or not all(isinstance(a, str) and a for a in value["sourceAnchors"])):
            return {}
        return value

    def fact(value):
        return value.get("value") if isinstance(value, dict) and value.get("status") == "specified" else None

    links = []
    for link in accepted:
        if link["kind"] != "Link":
            continue
        for die in link["endpoints"]:
            if by_id.get(die, {}).get("kind") != "Die":
                problems.append(dict(code="unresolved", id=link["id"], reference=die))
        ends = [scoped(endpoints, (link["id"], die)) if by_id.get(die, {}).get("kind") == "Die" else {}
                for die in link["endpoints"]]
        training = by_id.get(fact(link.get("trainingFsmRef")), {})
        rules = training.get("rules", []) if training.get("kind") == "TrainingRule" else []
        if training.get("kind") == "TrainingRule":
            rules = [training]
        training_rules = [dict(state=r.get("state"), acceptAllowed=fact(r.get("acceptAllowed"))) for r in rules]
        run = scoped(runtime, link["id"])
        result = chiplet_contract.evaluate_link(dict(
            endpoints=[{k: e.get(k) for k in ("width", "format", "creditUnit", "laneMap")} for e in ends],
            training=training_rules, recovery=run.get("recovery"),
            linkActive=run.get("linkActive"), acceptAllowed=run.get("acceptAllowed"),
            trainingState=run.get("trainingState")))
        result.update(id=link["id"], instancePath=link["instancePath"],
                      sourceAnchorRefs=link["sourceAnchorRefs"],
                      physical=[chiplet_contract.physical_check(k) for k in chiplet_contract.EXTERNAL])
        links.append(result)
    return dict(snapshot=snapshot, profile=profile, links=links, problems=problems, behaviorVerified=False)
