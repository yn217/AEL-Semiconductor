"""Compare resolved instances of one elaborated definition without guessing widths."""


def definition_instances(result, definition, offset=0, limit=50):
    if (not isinstance(definition, str) or not 1 <= len(definition) <= 512
            or type(offset) is not int or not 0 <= offset <= 99999
            or type(limit) is not int or not 1 <= limit <= 50):
        raise ValueError('invalid instance comparison')
    items, total = [], 0
    for row in result.get('items', []):
        if row.get('definitionRef') != definition:
            continue
        if offset <= total < offset + limit:
            items.append(dict(path=row['path'], parameters=row.get('parameters') or {},
                              ports=[dict(name=p['name'], direction=p.get('direction'),
                                          width=(p.get('width') or {}).get('resolved'))
                                     for p in row.get('ports', [])],
                              portsTruncated=row.get('portCount', 0) > len(row.get('ports', [])),
                              artifactId=row.get('artifactId'), line=row.get('line')))
        total += 1
    return dict(definitionRef=definition, items=items, total=total, offset=offset,
                nextOffset=offset + limit if offset + limit < total else None,
                partial=bool(result.get('truncated') or result.get('status') != 'elaborated'))
