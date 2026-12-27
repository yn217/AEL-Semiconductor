"""Candidate §8.4 review of existing connection IR and structural dependencies."""
from . import elaborated_design as design


def review_connectivity(connections, processes, source, identity, expected_identity):
    """Review supplied IR and source spans without inferring runtime propagation."""
    if identity != expected_identity:
        return dict(status='unknown', diagnostics=[dict(code='SCOPE_MISMATCH')])
    issues = []
    for index, connection in enumerate(connections):
        if connection.get('state') != 'connected' and connection.get('certainty') == 'exact':
            issues.append(dict(code='UNRESOLVED_EXACT', connection=index))
        if connection.get('direction') in ('inout', 'ref', 'interface') and connection.get('certainty') == 'exact':
            issues.append(dict(code='UNSUPPORTED_DIRECTION', connection=index))
        sources = {e.get('endpointId') for e in connection.get('sourceEndpoints', [])}
        targets = {e.get('endpointId') for e in connection.get('targetEndpoints', [])}
        for segment in connection.get('bitMapping') or []:
            if (segment.get('sourceEndpointId') not in sources or segment.get('targetEndpointId') not in targets or
                type(segment.get('length')) is not int or segment['length'] <= 0):
                issues.append(dict(code='INVALID_BIT_MAPPING', connection=index))
    classified = []
    for proc in processes:
        item = design.classify_process(proc)
        for role, span in item['spans'].items():
            start, end = span.get('start'), span.get('end')
            if (type(start) is not int or type(end) is not int or not 0 <= start <= end <= len(source) or
                source[start:end] != span.get('text')):
                issues.append(dict(code='SOURCE_SPAN_MISMATCH', process=proc.get('id'), role=role))
        classified.append(item)
    dependencies = design.classify_driver_load(processes)
    incomplete = (not dependencies['loadsComplete'] or bool(dependencies['unknownDriverProcesses']) or
                  any(c.get('certainty') != 'exact' for c in connections))
    return dict(status='unknown' if issues or incomplete else 'reviewed', diagnostics=issues,
                processes=classified, dependencies=dependencies, propagation='structural_only', executionEvidence=False)
