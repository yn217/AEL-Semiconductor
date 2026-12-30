"""Validate pinned STR-13 candidate quotes against Git blobs and the checkout."""
import argparse
import json
from pathlib import Path
import re
import subprocess


def validate(root, fixture):
    root = Path(root).resolve()

    def git(*args):
        return subprocess.check_output(['git', *args], cwd=root, stderr=subprocess.PIPE)

    files = {}
    for entry in fixture['files']:
        path, blob = entry['path'], entry['blobSha']
        if (not re.fullmatch(r'[a-f0-9]{40}', blob) or path in files
                or not (root / path).resolve().is_relative_to(root)):
            raise ValueError('Invalid fixture file')
        actual = git('hash-object', '--path=' + path, '--', path).decode().strip()
        if actual != blob:
            raise ValueError('Checkout differs from pinned blob: ' + path)
        data = git('cat-file', 'blob', blob)
        files[path] = (blob, data)
    checked = 0

    def walk(value):
        nonlocal checked
        if isinstance(value, list):
            for child in value:
                walk(child)
        elif isinstance(value, dict):
            if 'byteStart' in value or 'byteEnd' in value:
                path = value['path']
                blob, data = files[path]
                a, b = value['byteStart'], value['byteEnd']
                if (value['blobSha'] != blob or type(a) is not int or type(b) is not int
                        or not 0 <= a < b <= len(data) or data[a:b].decode('utf-8') != value['quote']):
                    raise ValueError('Invalid quote: ' + path)
                checked += 1
            else:
                for child in value.values():
                    walk(child)

    ids = set()
    for case in fixture['cases']:
        if case['id'] in ids:
            raise ValueError('Duplicate case ID')
        ids.add(case['id'])
        walk(case)
    return dict(cases=len(ids), spans=checked, files=len(files), status=fixture['status'])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('fixture', type=Path)
    args = parser.parse_args()
    print(json.dumps(validate(Path.cwd(), json.loads(args.fixture.read_text(encoding='utf-8'))),
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
