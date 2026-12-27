"""Validate the proposed M2 requirement-to-acceptance trace map for review."""

from sael.project.resources import RESOURCE_ROOT
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from release_gate import M2_ACCEPTANCE, M2_DEV_TASKS, M2_REQUIREMENTS, mapping_digest

ROOT = RESOURCE_ROOT
DEFAULT = ROOT / 'tests/contracts/m2-requirement-trace-candidate.json'
FIELDS = ('requirementId', 'devTaskId', 'acceptanceId')


def validate(document, root=ROOT):
    """Check identity and coverage; semantic correctness still needs review."""
    if document.get('status') != 'candidate_pending_review':
        raise ValueError('This map must remain a review candidate')
    sources = document.get('sources')
    if not isinstance(sources, list) or not sources:
        raise ValueError('Source documents required')
    if any(not isinstance(name, str) for name in sources) or len(set(sources)) != len(sources):
        raise ValueError('Invalid or duplicate source documents')
    digests = document.get('sourceDigests')
    if not isinstance(digests, dict) or set(digests) != set(sources):
        raise ValueError('Source digests must cover exactly the source documents')
    texts = []
    for name in sources:
        path = (root / name).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file():
            raise ValueError('Invalid source document: ' + name)
        content = path.read_bytes().replace(b'\r\n', b'\n')
        if sha256(content).hexdigest() != digests[name]:
            raise ValueError('Source document changed; review required: ' + name)
        texts.append(content.decode('utf8'))
    source_ids = set(re.findall(r'\b(?:PRD|DEV|AT|UIA|WEB-AT|DT-AT|OPC-AT|EXP-AT|GREV-AT)-\d+\b', '\n'.join(texts)))
    required = (M2_REQUIREMENTS, M2_DEV_TASKS, M2_ACCEPTANCE)
    seen, coverage = set(), [set(), set(), set()]
    rows = document.get('rows')
    if not isinstance(rows, list) or not rows:
        raise ValueError('Trace rows required')
    for row in rows:
        if not isinstance(row, dict) or set(row) != set(FIELDS):
            raise ValueError('Invalid trace row')
        triple = tuple(row[field] for field in FIELDS)
        if any(not isinstance(value, str) or value not in allowed or value not in source_ids
               for value, allowed in zip(triple, required)) or triple in seen:
            raise ValueError('Unknown or duplicate trace row: ' + str(triple))
        seen.add(triple)
        for values, value in zip(coverage, triple):
            values.add(value)
    for field, allowed, present in zip(FIELDS, required, coverage):
        if allowed != present:
            raise ValueError(field + ' missing: ' + ', '.join(sorted(allowed - present)))
    return dict(status='candidate_pending_review', rows=len(rows), mappingDigest=mapping_digest(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('map', nargs='?', type=Path, default=DEFAULT)
    args = parser.parse_args()
    try:
        result = validate(json.loads(args.map.read_text(encoding='utf8')))
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, str(error) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
