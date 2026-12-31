"""Compare resolved instances of one elaborated definition without guessing widths."""
import hashlib
import json


def instance_identity(segments):
    """Snapshot-local identity from structured paths, including escaped names and indices."""
    if not isinstance(segments, list) or not segments:
        return None
    raw = json.dumps(segments, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def definition_index(result):
    """Index references to immutable published rows once per elaboration result."""
    index = DefinitionIndex()
    for row in result.get('items', []):
        ref = row.get('definitionRef')
        if isinstance(ref, str) and ref:
            group = index.setdefault(ref, [])
            position = len(group)
            group.append(row)
            for key in ((ref, 'path', row.get('path')), (ref, 'id', instance_identity(row.get('pathSegments')))):
                if key[-1] is not None:
                    index.positions[key] = None if key in index.positions else position
    return index


class DefinitionIndex(dict):
    def __init__(self):
        super().__init__()
        self.positions = {}


def definition_instances(result, definition, offset=0, limit=50, *, index=None, selected=None, selected_id=None):
    if (not isinstance(definition, str) or not 1 <= len(definition) <= 512
            or type(offset) is not int or not 0 <= offset <= 99999
            or type(limit) is not int or not 1 <= limit <= 50
            or selected is not None and (not isinstance(selected, str) or not 1 <= len(selected) <= 512)
            or selected_id is not None and (not isinstance(selected_id, str) or len(selected_id) != 64
                or any(c not in '0123456789abcdef' for c in selected_id))
            or selected is not None and selected_id is not None):
        raise ValueError('invalid instance comparison')
    index = definition_index(result) if index is None else index
    rows = index.get(definition, ())
    selection_found = None
    if selected is not None or selected_id is not None:
        if isinstance(index, DefinitionIndex):
            key = (definition, 'id', selected_id) if selected_id is not None else (definition, 'path', selected)
            position = index.positions.get(key)
        else:
            matches = [i for i, row in enumerate(rows) if (instance_identity(row.get('pathSegments')) == selected_id
                       if selected_id is not None else row.get('path') == selected)]
            position = matches[0] if len(matches) == 1 else None
        selection_found = position is not None
        if selection_found:
            offset = position // limit * limit
    items = []
    for row in rows[offset:offset + limit]:
        items.append(dict(path=row['path'], instanceId=instance_identity(row.get('pathSegments')),
                              parameters=row.get('parameters') or {},
                              parameterBindings=row.get('parameterBindings') or [],
                              ports=[dict(name=p['name'], direction=p.get('direction'),
                                          width=(p.get('width') or {}).get('resolved'))
                                     for p in row.get('ports', [])],
                              portsTruncated=row.get('portCount', 0) > len(row.get('ports', [])),
                              artifactId=row.get('artifactId'), line=row.get('line')))
    total = len(rows)
    return dict(definitionRef=definition, items=items, total=total, offset=offset,
                nextOffset=offset + limit if offset + limit < total else None,
                partial=bool(result.get('truncated') or result.get('status') != 'elaborated'),
                **(dict(selectionFound=selection_found) if selected is not None or selected_id is not None else {}))
