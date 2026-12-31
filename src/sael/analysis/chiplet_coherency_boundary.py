"""Read-only candidate comparison of explicitly declared chiplet/coherency boundaries.

This does not infer ordering or reset semantics from a link state or protocol name.
"""
import argparse
import json

TOPICS = ('ordering', 'reset', 'exception')


def compare(document):
    """Compare declarations for named boundaries in one pinned snapshot and profile."""
    if not isinstance(document, dict) or not all(isinstance(document.get(k), str) and document[k]
                                                  for k in ('snapshotId', 'profileId')):
        raise ValueError('snapshotId and profileId are required')
    rows = []
    boundaries = document.get('boundaries')
    if not isinstance(boundaries, list) or not boundaries:
        raise ValueError('explicit boundaries are required')
    seen = set()
    for boundary in boundaries:
        if not isinstance(boundary, dict) or not isinstance(boundary.get('id'), str) or not boundary['id']:
            raise ValueError('boundary id required')
        if boundary['id'] in seen:
            raise ValueError('duplicate boundary id')
        seen.add(boundary['id'])
        for topic in TOPICS:
            declarations = []
            for side in ('chiplet', 'coherency'):
                source = boundary.get(side)
                if not isinstance(source, dict):
                    break
                if any(source.get(k) != document[k] for k in ('snapshotId', 'profileId')):
                    break
                value = source.get(topic)
                if (not isinstance(value, dict)
                        or not all(isinstance(value.get(k), str) and value[k].strip()
                                   for k in ('ruleId', 'anchor', 'contractKey'))
                        or value.get('scopeRef') != boundary['id']
                        or value.get('reviewState') != 'approved'
                        or not isinstance(value.get('definition'), dict) or not value['definition']):
                    break
                declarations.append(value)
            if len(declarations) != 2:
                rows.append(dict(boundaryId=boundary['id'], topic=topic, status='unknown'))
            else:
                a, b = declarations
                # Keys identify declarations. Compare their explicit contents,
                # including assumptions, before treating them as equivalent.
                rows.append(dict(boundaryId=boundary['id'], topic=topic,
                                 status='match' if json.dumps(a['definition'], sort_keys=True)
                                 == json.dumps(b['definition'], sort_keys=True) else 'conflict',
                                 chiplet=a, coherency=b))
    return dict(snapshotId=document['snapshotId'], profileId=document['profileId'],
                status='conflict' if any(r['status'] == 'conflict' for r in rows) else
                'unknown' if any(r['status'] == 'unknown' for r in rows) else 'match', rows=rows,
                scope='declared-boundary-candidate')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input')
    args = parser.parse_args()
    with open(args.input, encoding='utf-8') as stream:
        print(json.dumps(compare(json.load(stream)), ensure_ascii=False, indent=2))
