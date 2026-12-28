"""Load the instance-scoped chiplet type candidate without changing record.schema."""
import json
from functools import lru_cache

from sael.project.resources import RESOURCE_ROOT


@lru_cache(maxsize=1)
def instance_validator():
    from jsonschema import Draft202012Validator
    path = RESOURCE_ROOT / "contracts/schemas/chiplet-instance-candidate.schema.json"
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))


def load_chiplet_instances(records, *, snapshot, profile):
    """Validate common instance scope and reuse the existing chiplet reference checks."""
    from sael.source.model_loader import load_chiplet_contract

    problems, legacy, originals = [], [], {}
    for index, record in enumerate(records):
        errors = sorted(e.message for e in instance_validator().iter_errors(record))
        if errors:
            ident = record.get("id", "#%d" % index) if isinstance(record, dict) else "#%d" % index
            problems.append(dict(id=ident, code="schema", detail=errors[0]))
            continue
        base = {key: value for key, value in record.items() if key != "instancePath"}
        legacy.append(base)
        originals[id(base)] = record
    accepted, base_problems = load_chiplet_contract(legacy, snapshot=snapshot, profile=profile)
    return [originals[id(record)] for record in accepted], problems + base_problems
