"""Wait-dependency cycle candidates (EXT-117, docs/deadlock-livelock-analysis-contract.md v0.54 §2-3, §5, §8).

Static candidate extraction only. A cycle is a candidate, never a deadlock witness or proof.
Overall classification:
  cycle_candidate      - at least one SCC / self loop in the waiter -> wait-target graph,
  no_cycle_in_model    - complete premises and no cycle; valid only under the supplied model,
  insufficient_premise - no cycle found but some premise is missing (alternatives not obtained,
                         undeclared target, no source reference); absence is not claimed.
alternatives: list of OR choices, each a list of node ids (AND). None/missing = not obtained (unknown);
[] = explicitly unreleasable; [[]] = immediately releasable (clause adds no edge).
"""

from collections import deque
from copy import deepcopy

CONTRACT_VERSION = '0.54'
NODE_KINDS = ('transaction', 'resource', 'channel', 'environment')
LIMITATIONS = (
    'Structural candidate only; deadlock is not established or excluded.',
    'Reachability, guard satisfiability, external release and fairness are not checked.',
    'Absence of a cycle holds only for the supplied model and assumptions.',
)


def _scc(nodes, adjacency):
    index, low, on_stack, stack, result, counter = {}, {}, set(), [], [], [0]
    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(adjacency.get(root, ())))]
        index[root] = low[root] = counter[0]
        counter[0] += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, children = work[-1]
            advanced = False
            for child in children:
                if child not in index:
                    index[child] = low[child] = counter[0]
                    counter[0] += 1
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(adjacency.get(child, ()))))
                    advanced = True
                    break
                if child in on_stack:
                    low[node] = min(low[node], index[child])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                component = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                result.append(sorted(component))
    return result


def _cycle_witness(component, adjacency, clause_by_edge):
    """Return one actual directed cycle inside an SCC, with edge evidence refs.

    An SCC's sorted members are not necessarily a path. This is a structural
    witness only and contains no claim about simultaneous enabled guards.
    """
    members = set(component)
    root = component[0]
    first = next(n for n in adjacency[root] if n in members)
    parents = {first: None}
    queue = deque([first])
    while root not in parents:
        current = queue.popleft()
        for child in adjacency.get(current, ()):
            if child in members and child not in parents:
                parents[child] = current
                queue.append(child)
    tail = [root]
    while parents[tail[-1]] is not None:
        tail.append(parents[tail[-1]])
    path = [root] + list(reversed(tail))
    return dict(nodeRefs=path, edges=[dict(waiterRef=a, targetRef=b,
        waitClauseRefs=sorted(set(clause_by_edge[(a, b)]))) for a, b in zip(path, path[1:])])


def analyze(model):
    if not isinstance(model, dict):
        raise ValueError('Wait model must be an object')
    if not isinstance(model.get('nodes'), list) or not isinstance(model.get('clauses'), list):
        raise ValueError('Wait model requires nodes and clauses')
    nodes = {}
    for node in model.get('nodes') or []:
        if not isinstance(node, dict) or not isinstance(node.get('id'), str) or not node['id']:
            raise ValueError('Wait node requires an ID')
        if node.get('kind') not in NODE_KINDS:
            raise ValueError('Unsupported wait node kind')
        if node['id'] in nodes:
            raise ValueError('Duplicate wait node ID')
        nodes[node['id']] = node
    premise_gaps, edges, clause_by_edge = [], set(), {}
    clause_evidence, clause_ids = {}, set()
    if model.get('premisesComplete') is False:
        premise_gaps.append(dict(reason='scope_premises_incomplete'))
    if not nodes:
        premise_gaps.append(dict(reason='nodes_not_obtained'))
    clauses = model.get('clauses') or []
    for i, clause in enumerate(clauses):
        if not isinstance(clause, dict):
            raise ValueError('Wait clause must be an object')
        if clause.get('id') is not None and not isinstance(clause['id'], str):
            raise ValueError('Wait clause ID must be a string')
        if clause.get('waiterRef') is not None and not isinstance(clause['waiterRef'], str):
            raise ValueError('Waiter reference must be a string')
        if clause.get('sourceRefs') is not None and (not isinstance(clause['sourceRefs'], list) or
                any(not isinstance(ref, str) for ref in clause['sourceRefs'])):
            raise ValueError('Source references must be strings')
        ref = clause.get('id') or f'clause[{i}]'
        if ref in clause_ids:
            raise ValueError('Duplicate wait clause ID')
        clause_ids.add(ref)
        # Retain the supplied provenance and OR/AND structure for review, even
        # when the clause is incomplete. Unknown alternatives stay None.
        clause_evidence[ref] = dict(id=ref, **{k: deepcopy(clause.get(k)) for k in
            ('waiterRef', 'alternatives', 'sourceRefs', 'guardRef', 'eventRef', 'certainty')})
        waiter = clause.get('waiterRef')
        if waiter not in nodes:
            premise_gaps.append(dict(clauseRef=ref, reason='waiter_not_declared'))
            continue
        if not clause.get('sourceRefs'):
            premise_gaps.append(dict(clauseRef=ref, reason='no_source_reference'))
        alternatives = clause.get('alternatives')
        if alternatives is None:
            premise_gaps.append(dict(clauseRef=ref, reason='alternatives_not_obtained'))
            continue
        if not isinstance(alternatives, list) or any(
                not isinstance(choice, list) or any(not isinstance(t, str) for t in choice)
                for choice in alternatives):
            raise ValueError('Wait alternatives must be lists of node IDs')
        for choice in alternatives:
            for target in choice:
                if target not in nodes:
                    premise_gaps.append(dict(clauseRef=ref, reason='target_not_declared', target=target))
                    continue
                edges.add((waiter, target))
                clause_by_edge.setdefault((waiter, target), []).append(ref)
    adjacency = {}
    for waiter, target in sorted(edges):
        adjacency.setdefault(waiter, []).append(target)
    components = _scc(sorted(nodes), adjacency)
    component_of = {node: i for i, members in enumerate(components) for node in members}
    refs_by_component, escapes_by_component = {}, {}
    # Index evidence once. Scanning every edge and clause for every SCC
    # becomes quadratic for large hierarchies with many small cycles.
    for (a, b), refs in clause_by_edge.items():
        group = component_of[a]
        if group == component_of[b]:
            refs_by_component.setdefault(group, set()).update(refs)
    for i, clause in enumerate(clauses):
        group = component_of.get(clause.get('waiterRef'))
        alternatives = clause.get('alternatives')
        if group is not None and alternatives is not None and any(
                not any(component_of.get(target) == group for target in choice)
                for choice in alternatives):
            escapes_by_component.setdefault(group, []).append(clause.get('id') or f'clause[{i}]')
    candidates = []
    for group, component in enumerate(components):
        if len(component) == 1 and (component[0], component[0]) not in edges:
            continue
        refs = sorted(refs_by_component.get(group, ()))
        escapes = sorted(escapes_by_component.get(group, ()))
        candidates.append(dict(
            kind='wait_cycle', status='candidate', members=component, waitClauseRefs=refs,
            escapeCandidateClauseRefs=escapes, closed=None if premise_gaps else not escapes,
            cycleWitness=_cycle_witness(component, adjacency, clause_by_edge),
            waitClauses=[deepcopy(clause_evidence[ref]) for ref in sorted(set(refs) | set(escapes))],
            sourceRefs=sorted({source for ref in set(refs) | set(escapes)
                               for source in (clause_evidence[ref]['sourceRefs'] or [])}),
            deadlockStatus='unknown',
            limitations=list(LIMITATIONS)))
    if candidates:
        classification = 'cycle_candidate'
    elif premise_gaps:
        classification = 'insufficient_premise'
    else:
        classification = 'no_cycle_in_model'
    return dict(contractVersion=CONTRACT_VERSION, classification=classification,
                findings=candidates, premiseGaps=premise_gaps, limitations=list(LIMITATIONS),
                premisesComplete=not premise_gaps, deadlockStatus='unknown',
                scopeRef=model.get('scopeRef'), scopeDigest=model.get('scopeDigest'),
                assumptionRefs=deepcopy(model.get('assumptionRefs') or []),
                independentlyReviewed=False)
