"""Candidate data types for docs/71 section 6.1 (TraceGraphQuery, GraphNode, GraphEdge).

Enumerations are not defined by the spec, so values are kept as opaque strings.
Only an explicit 'approved' review state is shown as approved; anything else is
never approved-colored, and unrecognized values are reported as 'unknown'.
"""

_QUERY_REQUIRED = ('snapshotId', 'profileId', 'rootRefs', 'direction', 'relationKinds',
                   'reviewStates', 'maxDepth', 'nodeBudget')
_QUERY_ALLOWED = _QUERY_REQUIRED + ('cursor',)
_NODE_REQUIRED = ('entityRef', 'kind', 'label', 'quality')
_NODE_ALLOWED = _NODE_REQUIRED + ('fieldRef',)
_EDGE_FIELDS = ('traceId', 'from', 'to', 'relation', 'role', 'reviewState', 'resolutionState', 'direct')
_NON_APPROVED = ('candidate', 'stale')


def _check_keys(doc, required, allowed, what):
    if not isinstance(doc, dict):
        raise ValueError(what + ' must be an object')
    missing = [k for k in required if k not in doc]
    if missing:
        raise ValueError(what + ' missing: ' + ', '.join(missing))
    extra = sorted(set(doc) - set(allowed))
    if extra:
        raise ValueError(what + ' unknown fields: ' + ', '.join(extra))


def _text(value, name):
    if not isinstance(value, str) or not value:
        raise ValueError(name + ' must be a non-empty string')


def _int(value, name, minimum):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(name + ' must be an integer >= %d' % minimum)


def _text_list(value, name, nonempty):
    if not isinstance(value, list) or (nonempty and not value):
        raise ValueError(name + ' must be a' + (' non-empty' if nonempty else '') + ' list')
    for item in value:
        _text(item, name + ' item')
    if len(set(value)) != len(value):
        raise ValueError(name + ' has duplicates')


def _ref_key(value, field=None):
    """Use the same entity and field identity for nodes and edge endpoints."""
    if isinstance(value, dict):
        entity = value.get('entityRef', value.get('id'))
        if isinstance(entity, dict):
            entity, nested_field = _ref_key(entity)
        else:
            nested_field = None
        if value.get('id') is not None and value['id'] != entity:
            raise ValueError('Conflicting entity references')
        if (value.get('fieldRef') is not None and value.get('fieldId') is not None
                and value['fieldRef'] != value['fieldId']):
            raise ValueError('Conflicting field references')
        ref_field = value.get('fieldRef', value.get('fieldId'))
        if nested_field is not None and ref_field is not None and nested_field != ref_field:
            raise ValueError('Conflicting field references')
        ref_field = ref_field if ref_field is not None else nested_field
        if field is not None and ref_field is not None and field != ref_field:
            raise ValueError('Conflicting field references')
        field = field if field is not None else ref_field
    else:
        entity = value
    _text(entity, 'entityRef')
    if field is not None:
        _text(field, 'fieldRef')
    return (entity, field)


def validate_query(query):
    _check_keys(query, _QUERY_REQUIRED, _QUERY_ALLOWED, 'TraceGraphQuery')
    _text(query['snapshotId'], 'snapshotId')
    _text(query['profileId'], 'profileId')
    roots = query['rootRefs']
    if not isinstance(roots, list) or not roots:
        raise ValueError('rootRefs must be a non-empty list')
    if len({_ref_key(ref) for ref in roots}) != len(roots):
        raise ValueError('rootRefs has duplicates')
    _text(query['direction'], 'direction')
    _text_list(query['relationKinds'], 'relationKinds', False)
    _text_list(query['reviewStates'], 'reviewStates', False)
    _int(query['maxDepth'], 'maxDepth', 0)
    _int(query['nodeBudget'], 'nodeBudget', 1)
    if 'cursor' in query:
        _text(query['cursor'], 'cursor')
    return query


def validate_node(node):
    _check_keys(node, _NODE_REQUIRED, _NODE_ALLOWED, 'GraphNode')
    _ref_key(node['entityRef'], node.get('fieldRef'))
    for name in ('kind', 'label', 'quality', 'fieldRef'):
        if name in node:
            _text(node[name], name)
    return node


def validate_edge(edge):
    _check_keys(edge, _EDGE_FIELDS, _EDGE_FIELDS, 'GraphEdge')
    for name in ('from', 'to'):
        _ref_key(edge[name])
    for name in ('traceId', 'relation', 'role', 'reviewState', 'resolutionState'):
        _text(edge[name], name)
    if not isinstance(edge['direct'], bool):
        raise ValueError('direct must be a boolean')
    return edge


def validate_graph(nodes, edges, snapshot_id=None, query=None, profile_id=None):
    """Check identity, endpoint resolution, snapshot match and node budget."""
    seen = set()
    for node in nodes:
        validate_node(node)
        key = _ref_key(node['entityRef'], node.get('fieldRef'))
        if key in seen:
            raise ValueError('Duplicate node: %s' % (key,))
        seen.add(key)
    refs = seen
    trace_ids = set()
    for edge in edges:
        validate_edge(edge)
        if edge['traceId'] in trace_ids:
            raise ValueError('Duplicate traceId: ' + edge['traceId'])
        trace_ids.add(edge['traceId'])
        if _ref_key(edge['from']) not in refs or _ref_key(edge['to']) not in refs:
            raise ValueError('Edge endpoint is not a node: ' + edge['traceId'])
    if query is not None:
        validate_query(query)
        if snapshot_id is not None and snapshot_id != query['snapshotId']:
            raise ValueError('snapshotId mismatch; graph is stale for this query')
        if profile_id is not None and profile_id != query['profileId']:
            raise ValueError('profileId mismatch; graph is stale for this query')
        if len(nodes) > query['nodeBudget']:
            raise ValueError('Node count exceeds nodeBudget; result must be partial')
    return True


def review_class(edge):
    """Display class that never maps candidate/stale/unrecognized states to approved."""
    state = edge.get('reviewState')
    if edge.get('resolutionState') == 'stale' or state == 'stale':
        return 'stale'
    if state == 'approved':
        return 'approved'
    if state in ('proposed', 'reproposed'):
        return 'candidate'
    if state in _NON_APPROVED:
        return state
    return 'unknown'


def inferred_path(edges, path_trace_ids):
    """Return the ordered edges of an inferred path; never synthesizes a direct edge."""
    by_id = {e['traceId']: e for e in edges}
    result = []
    for tid in path_trace_ids:
        if tid not in by_id:
            raise ValueError('Unknown traceId in path: ' + tid)
        result.append(by_id[tid])
    for a, b in zip(result, result[1:]):
        if _ref_key(a['to']) != _ref_key(b['from']):
            raise ValueError('Path edges are not contiguous: %s -> %s' % (a['traceId'], b['traceId']))
    return result
