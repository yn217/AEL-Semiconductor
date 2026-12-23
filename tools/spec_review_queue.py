"""List changed specification sections against a pinned Git blob inventory.

This read-only report identifies review work. It never approves a section.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
HEADING = re.compile(r'^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*$')
HEADING_CLOSE = re.compile(r'[ \t]+#+$')
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})')


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def normalized(raw):
    return raw.replace(b'\r\n', b'\n')


def blob_id(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def sections(raw):
    """Flat heading sections; fenced headings remain part of their section."""
    lines = normalized(raw).decode('utf-8-sig').splitlines(keepends=True)
    result, stack, fence = [], [], None
    start, key = 0, ()

    def add(end):
        content = ''.join(lines[start:end])
        if content.strip():
            result.append(dict(path=key, startLine=start+1, endLine=end,
                               digest=hashlib.sha256(content.encode()).hexdigest()))

    for i, line in enumerate(lines):
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not line[marker.end():].strip():
                fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        heading = HEADING.match(line.rstrip('\r\n'))
        if not heading:
            continue
        add(i)
        level = len(heading[1])
        title = HEADING_CLOSE.sub('', heading[2])
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, title))
        start, key = i, tuple(title for _, title in stack)
    add(len(lines))
    return result


def compare_sections(old, new):
    """Match unique heading paths only. Duplicate paths require review."""
    before, after = Counter(s['path'] for s in old), Counter(s['path'] for s in new)
    old_unique = {s['path']: s for s in old if before[s['path']] == 1}
    new_unique = {s['path']: s for s in new if after[s['path']] == 1}
    changes = []
    for section in new:
        key = section['path']
        prior = old_unique.get(key) if after[key] == 1 else None
        if before[key] > 1 or after[key] > 1:
            state = 'ambiguous'
        elif prior and prior['digest'] == section['digest']:
            continue
        else:
            state = 'changed' if prior else 'added'
        changes.append(dict(state=state, before=prior, after=section))
    for section in old:
        if section['path'] not in new_unique and after[section['path']] == 0:
            changes.append(dict(state='removed', before=section, after=None))
    return changes


def in_scope(path):
    return (path in ('README.md', 'AGENTS.md') or
            path.startswith('docs/') and path.endswith('.md') or
            path.startswith(('api/', 'db/', 'schemas/', 'contracts/', 'tests/contracts/')))


def report(inventory, paths=()):
    baseline = {entry['path']: entry['blob'] for entry in inventory['entries']}
    if len(baseline) != len(inventory['entries']) or any(
            not re.fullmatch(r'[a-f0-9]{40}', oid) or '\\' in name or
            name.startswith('/') or '..' in name.split('/') for name, oid in baseline.items()):
        raise ValueError('Invalid baseline paths or blob IDs')
    tracked = set(git('ls-files', '-z').decode('utf8').split('\0'))
    names = sorted(p for p in set(baseline) | tracked if p and in_scope(p) and (not paths or p in paths))
    files = []
    # One Git process serves all baseline blobs, including on Windows.
    with subprocess.Popen(['git', 'cat-file', '--batch'], cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as batch:
        def read_blob(oid):
            batch.stdin.write(oid.encode('ascii') + b'\n'); batch.stdin.flush()
            header = batch.stdout.readline().split()
            if len(header) != 3 or header[1] != b'blob':
                raise ValueError('Baseline blob unavailable: ' + oid)
            raw = batch.stdout.read(int(header[2]))
            if batch.stdout.read(1) != b'\n':
                raise ValueError('Invalid Git batch response')
            return raw
        for name in names:
            path, old_id = ROOT / name, baseline.get(name)
            if not path.is_file():
                row = dict(path=name, state='removed', baselineBlob=old_id)
                if old_id and name.endswith('.md'):
                    row['sections'] = compare_sections(sections(read_blob(old_id)), [])
                files.append(row)
                continue
            raw = path.read_bytes()
            if path.suffix.lower() in {'.md', '.json', '.sql', '.yaml', '.yml', '.txt', '.csv'}:
                raw = normalized(raw)
            current_id = blob_id(raw)
            if current_id == old_id:
                continue
            row = dict(path=name, state='changed' if old_id else 'added',
                       baselineBlob=old_id, currentBlob=current_id)
            if name.endswith('.md'):
                row['sections'] = compare_sections(sections(read_blob(old_id)) if old_id else [], sections(raw))
            files.append(row)
    return dict(baselineCommit=inventory['baselineCommit'], fullReviewComplete=False,
                changedFiles=files, note='Review candidates only; non-Markdown files require contract review.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory', type=Path, default=ROOT / 'tests/contracts/specification-review-inventory-v092.json')
    parser.add_argument('--path', action='append', default=[], help='Limit to an exact repository path')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    try:
        result = report(json.loads(args.inventory.read_text(encoding='utf8')), args.path)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Review inventory failed: {error}\n')
    text = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.write_text(text, encoding='utf8')
    else:
        print(text, end='')


if __name__ == '__main__':
    main()
