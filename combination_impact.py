"""Candidate dependency digests and impact traversal for validated Core inputs.

This is a derived index. It does not establish review or execution validity.
Keys are (kind, id, field_id_or_none, profile_id) tuples.
"""
from collections import defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
import json


def canonical(value):
    def check(item):
        if item is None or type(item) is bool:
            return
        if type(item) is int and abs(item) <= 9007199254740991:
            return
        if type(item) is str:
            item.encode('utf8', errors='strict')
            return
        if isinstance(item, (list, tuple)):
            for child in item:
                check(child)
            return
        if isinstance(item, dict) and all(type(key) is str for key in item):
            for key, child in item.items():
                check(key)
                check(child)
            return
        raise ValueError('Unsupported canonical value')
    check(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf8')


def digest(purpose, payload):
    if purpose not in {'meaning', 'scope', 'evaluation', 'approval', 'execution'}:
        raise ValueError('Unknown digest purpose')
    return sha256(canonical(['COMB-DIGEST-1', purpose, payload])).hexdigest()


_MEANING_FIELDS = {
    'DecisionTable': 'componentRef instancePath axes outputs rules domainConstraints',
    'OperationDefinition': 'componentRef instancePath resourceRefs phases',
    'InteractionCase': 'componentRef instancePath domainRef occurrences relations resourceRelations initialConditions steps expectations resourceBindings',
    'DomainDefinition': 'componentRef instancePath clock edge clockKind resetRefs',
    'ResourceDefinition': 'componentRef instancePath resourceKind identityAxes domainRef',
    'ObservableDefinition': 'location domainRef valueType role allowedPhases',
    'ExplorationPlan': 'tableRefs operationRefs interactionRefs relationKinds maxArity maxCases',
    'GapRecord': 'gapKind targets requirementRefs searchScope reason assumptions',
    'CaseAssessment': 'target axis value scopeDigest previousAssessmentId reason',
    'GapAction': 'gapRef gapRevision gapDigest previousActionId action reason relatedRefs recheckSnapshotId evaluationDigest',
}
_SETS = {'sourceAnchorRefs', 'resourceRefs', 'resetRefs', 'tableRefs', 'operationRefs',
         'interactionRefs', 'allowedPhases', 'relationKinds', 'requirementRefs'}
_COMMON = {'schemaVersion', 'kind', 'id', 'profileId', 'sourceAnchorRefs'}
_METADATA = {'title', 'owner', 'revision', 'lifecycle', 'baseSnapshotId'}


def meaning_digest(record):
    """Project a schema-validated candidate record using the v0.30 field rules."""
    kind = record['kind']
    if kind not in _MEANING_FIELDS:
        raise ValueError('Unsupported meaning projection')
    fields = _COMMON | set(_MEANING_FIELDS[kind].split())
    ignored = _METADATA | ({'inputDigest'} if kind == 'ExplorationPlan' else set())
    if record.keys() - fields - ignored:
        raise ValueError('Unknown meaning field')
    projection = {}
    for field in fields & record.keys():
        value = record[field]
        if field in _SETS:
            encoded = [canonical(item) for item in value]
            if len(set(encoded)) != len(encoded):
                raise ValueError('Duplicate set member')
            value = sorted(value, key=canonical)
        projection[field] = value
    return digest('meaning', projection)


@dataclass(frozen=True)
class Node:
    meaning: str | None
    raw: str | None = None
    location: tuple | None = None


class DependencyIndex:
    def __init__(self, nodes, edges):
        self.nodes = dict(nodes)
        self.edges = frozenset(edges)  # (consumer, provider, role, required)
        self.providers = defaultdict(list)
        self.consumers = defaultdict(list)
        for consumer, provider, role, required in sorted(self.edges, key=canonical):
            self.providers[consumer].append((provider, role, required))
            self.consumers[provider].append(consumer)

    def scope(self, target, profile_digest, rule_version, *, max_nodes=100000, max_edges=500000):
        visited, edges, missing = set(), set(), set()
        queue = deque([target])
        complete = True
        while queue:
            key = queue.popleft()
            if key in visited:
                continue
            if len(visited) >= max_nodes:
                complete = False
                missing.add(key)
                break
            visited.add(key)
            node = self.nodes.get(key)
            if node is None or node.meaning is None:
                missing.add(key)
                continue
            for provider, role, required in self.providers.get(key, ()):
                if len(edges) >= max_edges:
                    complete = False
                    missing.add(provider)
                    break
                edges.add((key, provider, role, required))
                if provider in self.nodes:
                    queue.append(provider)
                elif required:
                    missing.add(provider)
        if missing or not complete:
            return dict(digest=None, status='unknown', complete=False, missing=sorted(missing, key=canonical))
        nodes = [(key, self.nodes[key].meaning) for key in sorted(visited, key=canonical)]
        payload = [target, profile_digest, rule_version, nodes, sorted(edges, key=canonical)]
        return dict(digest=digest('scope', payload), status='defined', complete=True, missing=[])


def impact(before, after, *, max_visits=500000):
    """Traverse the union of reverse edges, retaining a shortest path per cause.

    The visit budget is global. Partial output is explicitly marked incomplete.
    """
    causes = {}
    for key in before.nodes.keys() | after.nodes.keys():
        old, new = before.nodes.get(key), after.nodes.get(key)
        if old is None:
            kind = 'added'
        elif new is None:
            kind = 'removed'
        elif old.meaning is None or new.meaning is None:
            kind = 'unresolved' if old != new or new.meaning is None else None
        elif old.meaning != new.meaning:
            kind = 'meaning_changed'
        elif old.location != new.location:
            kind = 'location_only'
        elif old.raw != new.raw:
            kind = 'metadata_only'
        else:
            kind = None
        if kind:
            causes[key] = kind
    for consumer, _, _, _ in before.edges ^ after.edges:
        causes.setdefault(consumer, 'dependency_changed')
    results, paths, visits = {}, {}, 0
    for cause in sorted(causes, key=canonical):
        queue = deque([cause])
        parents = paths[cause] = {cause: None}
        while queue:
            if visits >= max_visits:
                # Resume/recompute from this cause; do not imply the remaining
                # queue or later causes were explored.
                frontier = [cause, *sorted((k for k in causes if canonical(k) > canonical(cause)), key=canonical)]
                return dict(items=results, causes=causes, paths=paths, complete=False, frontier=frontier)
            key = queue.popleft()
            visits += 1
            results.setdefault(key, []).append(dict(cause=cause, kind=causes[cause]))
            consumers = set(before.consumers.get(key, ())) | set(after.consumers.get(key, ()))
            for consumer in sorted(consumers, key=canonical):
                if consumer not in parents:
                    parents[consumer] = key
                    queue.append(consumer)
    return dict(items=results, causes=causes, paths=paths, complete=True, frontier=[])


def impact_path(result, cause, target):
    """Materialize one shortest path only when the viewer requests it."""
    parents = result['paths'].get(cause, {})
    if target not in parents:
        return None
    path = []
    while target is not None:
        path.append(target)
        target = parents[target]
    return tuple(reversed(path))
