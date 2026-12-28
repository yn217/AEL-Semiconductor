"""Verify the DIR-04 viewer layout, URL compatibility and literal module imports."""
import argparse
import json
from pathlib import Path
import re
import sys
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sael.server.viewer_paths import CANONICAL_URLS, LEGACY_URLS, MOVED, resolve_static

LAYOUT = frozenset(('app', 'components', 'features', 'rendering', 'state', 'workers', 'services', 'styles', 'assets'))
IMPORT = re.compile(r'''(?:\bfrom\s*|\bimport\s*(?:\(\s*)?)["'](\.{1,2}/[^"']+)["']''')
LEDGER = ROOT / 'inventory/dir04-viewer-layout.json'


def inspect(viewer=ROOT / 'viewer', canonical=CANONICAL_URLS, legacy=LEGACY_URLS, moved=MOVED, resolve=resolve_static):
    errors = []
    files = sorted(p.relative_to(viewer).as_posix() for p in viewer.rglob('*') if p.is_file())
    for url in sorted(canonical & legacy):
        errors.append('canonical URL shadows legacy alias: ' + url)
    for old, target in sorted(moved.items()):
        if '/' + old not in legacy:
            errors.append('legacy URL not served: /' + old)
        elif resolve('/' + old) != target:
            errors.append('legacy URL resolves to wrong target: /' + old)
    for name in files:
        if name.split('/')[0] not in LAYOUT:
            errors.append('unclassified: ' + name)
        if '/' + name not in canonical:
            errors.append('unserved: ' + name)
    for url in sorted(canonical | legacy):
        target = resolve(url)
        if not target or not (viewer / target).is_file():
            errors.append('missing static target: ' + url)
    for name in files:
        if not name.endswith(('.js', '.mjs')):
            continue
        text = (viewer / name).read_text(encoding='utf-8')
        for match in IMPORT.finditer(text):
            url = urlsplit(urljoin('/' + name, match[1])).path
            target = resolve(url)
            if not target or not (viewer / target).is_file():
                errors.append(f'broken import: {name} -> {url}')
    return {'schema': 'dir04-viewer-layout/v1', 'files': files,
            'legacyAliases': {name: moved[name[1:]] for name in sorted(legacy)}}, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    ledger, errors = inspect()
    raw = json.dumps(ledger, ensure_ascii=False, indent=2) + '\n'
    if args.write and not errors:
        LEDGER.write_text(raw, encoding='utf-8', newline='\n')
    if not LEDGER.exists() or LEDGER.read_text(encoding='utf-8') != raw:
        errors.append('layout ledger differs')
    print('\n'.join(errors) if errors else f"OK: {len(ledger['files'])} viewer files")
    return bool(errors)


if __name__ == '__main__':
    sys.exit(main())
