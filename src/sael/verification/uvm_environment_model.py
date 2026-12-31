"""Validate UVM environment type candidates (docs/55 9.1); static, candidate and runtime sets stay separate."""

from sael.project.resources import RESOURCE_ROOT
from functools import lru_cache
import json
from pathlib import Path

SCHEMA = (RESOURCE_ROOT / 'contracts') / 'schemas' / 'uvm-environment-candidate.schema.json'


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
    bases = {c['id']: c['baseClassRef'] for c in doc.get('staticClasses', ())}
    visited = set()
    for cid in bases:
        path, positions = [], set()
        current = cid
        while current in bases and current not in visited:
            if current in positions:
                problems.append(f"staticClasses: inheritance cycle at {current!r}")
                break
            positions.add(current)
            path.append(current)
            current = bases[current]
        visited.update(path)
    for index, override in enumerate(doc.get('factoryOverrides', ())):
        for field in ('requestedTypeRef', 'replacementTypeRef'):
            ref = override[field]
            if ref != 'unknown' and ref not in classes:
                problems.append(f"factoryOverrides[{index}]: {field} {ref!r} is not a static class")
    for key in ('constructionCandidates', 'runtimeComponents'):
        for item in doc.get(key, ()):
            if item['declaredClassRef'] not in classes:
                problems.append(f"{key} {item['id']}: declaredClassRef {item['declaredClassRef']!r} is not a static class")
            if item.get('actualClassRef') not in (None, *classes):
                problems.append(f"{key} {item['id']}: actualClassRef is not a static class")
            if key == 'constructionCandidates' and item['quality'] == 'observed':
                problems.append(f"{key} {item['id']}: static construction cannot be observed runtime evidence")
            if key == 'runtimeComponents' and item['quality'] == 'static':
                problems.append(f"{key} {item['id']}: static candidate cannot be a runtime component")
    paths = set()
    for item in doc.get('runtimeComponents', ()):
        key = (item['runId'], tuple(item['pathSegments']))
        if key in paths:
            problems.append(f"runtimeComponents {item['id']}: duplicate path in run {item['runId']!r}")
        paths.add(key)
    for item in doc.get('tlmConnections', ()):
        if item['quality'] == 'observed' and not item.get('observedRunRef'):
            problems.append(f"tlmConnections {item['connectAnchor']}: observed connection requires observedRunRef")
    return problems


def unknown_fields(doc):
    """Paths whose value is the literal 'unknown'; callers must show these as unjudged, never as confirmed."""
    found = []
    classes = {c['id'] for c in doc.get('staticClasses', ())}
    for key, items in doc.items():
        if isinstance(items, list):
            for index, item in enumerate(items):
                found.extend(f'$.{key}[{index}].{name}' for name, value in item.items() if value == 'unknown')
                if key == 'staticClasses' and item['baseClassRef'] not in classes | {'unknown'}:
                    found.append(f'$.{key}[{index}].baseClassRef')
    return found


def load_candidate(doc, *, snapshot_id=None, profile_id=None):
    """Check a candidate document; returns errors and unknown paths and never fills in values.

    A document naming a different snapshot/profile than expected is an error; one that names none is unknown."""
    errors = check(doc)
    if errors:
        return {'ok': False, 'errors': errors, 'unknown': []}
    unknown = unknown_fields(doc)
    for name, expected in (('snapshotId', snapshot_id), ('profileId', profile_id)):
        if expected is None:
            continue
        if name not in doc:
            unknown.append(f'$.{name}')
        elif doc[name] != expected:
            errors.append(f'{name}: {doc[name]!r} differs from expected {expected!r}')
    return {'ok': not errors, 'errors': errors, 'unknown': unknown}
