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


def analyze(model):
    nodes = {}
    for node in model.get('nodes') or []:
        if node.get('kind') not in NODE_KINDS:
            raise ValueError('Unsupported wait node kind')
        nodes[node['id']] = node
    premise_gaps, edges, clause_by_edge = [], set(), {}
    clauses = model.get('clauses') or []
    for i, clause in enumerate(clauses):
        ref = clause.get('id') or f'clause[{i}]'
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
    candidates = []
    for component in _scc(sorted(nodes), adjacency):
        members = set(component)
        if len(component) == 1 and (component[0], component[0]) not in edges:
            continue
        refs = sorted({r for (a, b), rs in clause_by_edge.items() if a in members and b in members for r in rs})
        escapes = sorted(
            c.get('id') or f'clause[{i}]' for i, c in enumerate(clauses)
            if c.get('waiterRef') in members and c.get('alternatives') is not None
            and any(not (set(choice) & members) for choice in c['alternatives']))
        candidates.append(dict(
            kind='wait_cycle', status='candidate', members=component, waitClauseRefs=refs,
            escapeCandidateClauseRefs=escapes, closed=not escapes,
            limitations=list(LIMITATIONS)))
    if candidates:
        classification = 'cycle_candidate'
    elif premise_gaps:
        classification = 'insufficient_premise'
    else:
        classification = 'no_cycle_in_model'
    return dict(contractVersion=CONTRACT_VERSION, classification=classification,
                findings=candidates, premiseGaps=premise_gaps, limitations=list(LIMITATIONS),
                independentlyReviewed=False)
