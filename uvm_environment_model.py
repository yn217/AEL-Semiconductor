"""Validate UVM environment type candidates (docs/55 9.1); static, candidate and runtime sets stay separate."""
from functools import lru_cache
import json
from pathlib import Path

SCHEMA = Path(__file__).with_name('contracts') / 'schemas' / 'uvm-environment-candidate.schema.json'


@lru_cache(maxsize=1)
def validator():
    from jsonschema import Draft202012Validator
    return Draft202012Validator(json.loads(SCHEMA.read_text(encoding='utf-8')))


def check(doc):
    """Return a list of problems; empty means the candidate document is consistent."""
    if not isinstance(doc, dict):
        return ['document must be an object']
    problems = [f"{'/'.join(map(str, e.absolute_path)) or '/'}: {e.message}" for e in validator().iter_errors(doc)]
    if problems:
        return problems
    ids = {}
    for key in ('staticClasses', 'constructionCandidates', 'runtimeComponents', 'virtualInterfaces'):
        for item in doc.get(key, ()):
            if item['id'] in ids:
                problems.append(f"{key}: id {item['id']!r} already used in {ids[item['id']]}")
            ids.setdefault(item['id'], key)
    classes = {c['id'] for c in doc.get('staticClasses', ())}
    for key in ('constructionCandidates', 'runtimeComponents'):
        for item in doc.get(key, ()):
            if item['declaredClassRef'] not in classes:
                problems.append(f"{key} {item['id']}: declaredClassRef {item['declaredClassRef']!r} is not a static class")
            if item.get('actualClassRef') not in (None, *classes):
                problems.append(f"{key} {item['id']}: actualClassRef is not a static class")
    return problems
