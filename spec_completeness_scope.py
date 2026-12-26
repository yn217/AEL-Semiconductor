"""Small count adapter for the docs/83 fixed-scope rate contract."""

from spec_completeness import gate_dimension_rates


def scope_rate(scope):
    """Calculate a rate from a planned count and individually reviewed exclusions.

    Exclusion candidates do not reduce the denominator until explicitly approved.
    Counts belong to one scope; callers must not combine snapshots before calling.
    """
    if not isinstance(scope, dict):
        raise ValueError('scope must be an object')
    total, evaluated = scope.get('total'), scope.get('evaluated')
    for name, value in (('total', total), ('evaluated', evaluated)):
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError(name + ' must be a non-negative integer or null')
    exclusions = scope.get('exclusions')
    if not isinstance(exclusions, list):
        raise ValueError('exclusions must be a list')
    seen, approved = set(), 0
    for item in exclusions:
        if not isinstance(item, dict) or not isinstance(item.get('id'), str) or not item['id']:
            raise ValueError('exclusion id is required')
        if item['id'] in seen or type(item.get('approved')) is not bool:
            raise ValueError('exclusions need unique ids and boolean approval')
        seen.add(item['id'])
        approved += item['approved']
    if total is not None and len(seen) > total:
        raise ValueError('exclusions exceed planned targets')
    row = gate_dimension_rates(dict(expectedCount=None if total is None else str(total),
                                    evaluatedCount=None if evaluated is None else str(evaluated),
                                    excludedCount=str(len(seen)), excludedApprovedCount=str(approved)))
    result = row['evaluation']
    return dict(numerator=evaluated, denominator=None if row['applicable'] is None else int(row['applicable']),
                rate=result['rate'], reason=result['reason'])
