"""Compare resolved instances of one elaborated definition without guessing widths."""


def definition_index(result):
    """Index references to immutable published rows once per elaboration result."""
    index = {}
    for row in result.get('items', []):
        ref = row.get('definitionRef')
        if isinstance(ref, str) and ref:
            index.setdefault(ref, []).append(row)
    return index


def definition_instances(result, definition, offset=0, limit=50, *, index=None):
    if (not isinstance(definition, str) or not 1 <= len(definition) <= 512
            or type(offset) is not int or not 0 <= offset <= 99999
            or type(limit) is not int or not 1 <= limit <= 50):
        raise ValueError('invalid instance comparison')
    index = definition_index(result) if index is None else index
    rows = index.get(definition, ())
    items = []
    for row in rows[offset:offset + limit]:
        items.append(dict(path=row['path'], parameters=row.get('parameters') or {},
                              ports=[dict(name=p['name'], direction=p.get('direction'),
                                          width=(p.get('width') or {}).get('resolved'))
                                     for p in row.get('ports', [])],
                              portsTruncated=row.get('portCount', 0) > len(row.get('ports', [])),
                              artifactId=row.get('artifactId'), line=row.get('line')))
    total = len(rows)
    return dict(definitionRef=definition, items=items, total=total, offset=offset,
                nextOffset=offset + limit if offset + limit < total else None,
                partial=bool(result.get('truncated') or result.get('status') != 'elaborated'))
