"""90 §8.5 candidate updates using the existing expression and split engines.

The caller supplies version-pinned bindings and independently authorized
priority rules. No rule is inferred from writer order.
"""
from copy import deepcopy

from sael.core import expression_engine, expression_split

_CONTEXT = ("snapshotId", "profileId", "domainRef", "samplePhase")


def _scope(context):
    if not isinstance(context, dict) or not all(
            isinstance(context.get(k), str) and context[k].strip() for k in _CONTEXT):
        return None
    if context["samplePhase"] not in ("pre_sample", "sampled"):
        return None
    return tuple(context[k] for k in _CONTEXT)


def candidate_updates(pre, updates, *, context, authorized_priorities=None):
    """Evaluate specification expressions against one pre/sample binding set.

    Priorities must be supplied by a trusted caller after approval. Each rule
    names a writer, sourceRef and matching context. Merge is not supported.
    """
    updates = list(updates)
    scope = _scope(context)
    if scope is None or any(_scope(u.get("context")) != scope for u in updates):
        return {"status": "unknown", "post": None, "diagnostics": ["context missing or differs"]}
    rules = authorized_priorities or {}
    resolution, evidence = {}, {}
    writers = {(u["target"], u["id"]) for u in updates}
    for target, rule in rules.items():
        if (isinstance(rule, dict) and _scope(rule.get("context")) == scope
                and isinstance(rule.get("sourceRef"), str) and rule["sourceRef"].strip()
                and isinstance(rule.get("winner"), str)
                and (target, rule["winner"]) in writers):
            resolution[target] = rule["winner"]
            evidence[target] = rule["sourceRef"]

    def evaluate(text):
        def run(sample):
            result = expression_engine.evaluate_spec_expression(text, bindings=deepcopy(sample))
            return result["value"] if result["status"] == "value" else None
        return run

    prepared = [{"id": u["id"], "target": u["target"], "expr": evaluate(u["expression"])}
                for u in updates]
    result = expression_split.apply_updates(deepcopy(pre), prepared, resolution,
                                            phase="post_update", domain=context["domainRef"])
    return {"status": "candidate", **result, "priorityEvidence": evidence, "approved": False}
