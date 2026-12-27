"""Validate a scoped §9.1 memory candidate graph without promoting it."""
import json
from functools import lru_cache

from sael.project.resources import RESOURCE_ROOT
from sael.source.model_loader import load_memory_candidate


@lru_cache(maxsize=1)
def _validator():
    from jsonschema import Draft202012Validator

    path = RESOURCE_ROOT / "contracts/schemas/memory-contract-candidate.schema.json"
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))


def check_scoped_memory_candidates(records, *, snapshot, profile, instance_path, anchor_ids=None):
    """Check schema, source references and the existing memory graph rules.

    The graph is returned only when all records pass. An absent anchor catalog
    leaves source resolution unchecked. Unknown values remain unchanged.
    """
    def result(status, accepted=(), problems=(), unchecked=()):
        return dict(status=status, accepted=list(accepted), problems=list(problems),
                    uncheckedAnchors=list(unchecked), approved=False)

    if not all(isinstance(v, str) and v.strip() for v in (snapshot, profile)) or not (
        isinstance(instance_path, (tuple, list)) and instance_path
        and all(isinstance(v, str) and v.strip() for v in instance_path)
    ):
        return result("unknown", problems=[dict(code="scope_required")])
    records = list(records)
    if not records:
        return result("unknown", problems=[dict(code="records_required")])
    problems, unchecked = [], []
    catalog = None if anchor_ids is None else set(anchor_ids)
    for index, record in enumerate(records):
        error = next(_validator().iter_errors(record), None)
        if error:
            problems.append(dict(code="schema", index=index, message=error.message[:240]))
            continue
        rid = record["id"]
        if record["instancePath"] != list(instance_path):
            problems.append(dict(code="instance_mismatch", id=rid))
        if catalog is None:
            unchecked.append(rid)
        else:
            for ref in sorted(set(record["sourceAnchors"]) - catalog):
                problems.append(dict(code="unresolved_anchor", id=rid, ref=ref))
    if any(p["code"] == "schema" for p in problems):
        return result("invalid", problems=problems, unchecked=unchecked)
    accepted, findings = load_memory_candidate(records, snapshot=snapshot, profile=profile)
    problems.extend(findings)
    if problems:
        return result("invalid", problems=problems, unchecked=unchecked)
    return result("candidate", accepted=accepted, unchecked=unchecked)
