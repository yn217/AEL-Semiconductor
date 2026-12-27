"""Read-only spike for bounded, fixed STA/CDC text report subsets.

Fixtures are synthetic format examples, not vendor certification. No commands are executed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

MAX_BYTES = 16 * 1024 * 1024
SLACK = re.compile(r'^\s*slack\s+\((MET|VIOLATED)\)\s+(-?\d+(?:\.\d+)?)\s*$', re.I)
CDC = re.compile(r'^\s*Rule:\s*(\S+)\s+Severity:\s*(\S+)\s+Message:\s*(.+)$')


def inspect(root, relative, metadata):
    root = Path(root).resolve()
    rel = Path(relative)
    path = root / rel
    if rel.is_absolute() or '..' in rel.parts or path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError('report must be a local path within the allowed root')
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise ValueError('report missing or exceeds size limit')
    if not isinstance(metadata, dict) or not all(isinstance(metadata.get(k), str) and metadata[k]
            for k in ('tool', 'toolVersion', 'conditionsDigest', 'snapshotId', 'profileId', 'sha256', 'format')):
        raise ValueError('pinned tool, conditions and source metadata required')
    fmt = metadata['format']
    if fmt not in ('primetime-slack-subset', 'cdc-rule-subset'):
        raise ValueError('unsupported report format')
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != metadata['sha256']:
        raise ValueError('report digest mismatch')
    rows, unsupported = [], []
    pattern = SLACK if fmt == 'primetime-slack-subset' else CDC
    for number, line in enumerate(raw.decode('utf-8').splitlines(), 1):
        if not line.strip():
            continue
        match = pattern.fullmatch(line)
        if match:
            rows.append(dict(line=number, fields=list(match.groups())))
        else:
            unsupported.append(number)
    return dict(metadata=metadata, source=relative, rows=rows, unsupportedLines=unsupported,
                status='partial' if unsupported else 'parsed' if rows else 'unknown',
                executionVerified=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root')
    parser.add_argument('relative')
    parser.add_argument('metadata')
    args = parser.parse_args()
    print(json.dumps(inspect(args.root, args.relative, json.loads(Path(args.metadata).read_text(encoding='utf-8'))),
                     ensure_ascii=False, indent=2))
