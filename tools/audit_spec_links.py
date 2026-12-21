"""Check local Markdown file references in the current specification tree.

Checks inline links and reference definitions outside fenced code. Fragment
targets are counted separately and require a renderer-specific review.
"""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')
INLINE = re.compile(r'!?\[[^\]\n]*\]\(\s*(<[^>\n]+>|[^\s)]+)(?:\s+"[^"\n]*")?\s*\)')
REFERENCE = re.compile(r'^ {0,3}\[[^\]\n]+\]:\s*(<[^>\n]+>|\S+)')


def links(text):
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        matches = list(INLINE.finditer(line))
        definition = REFERENCE.match(line)
        if definition:
            matches.append(definition)
        for match in matches:
            yield number, match[1].removeprefix('<').removesuffix('>')


def audit(root, documents):
    root = Path(root).resolve()
    broken, counts = [], dict(documents=0, local=0, external=0, fragments=0)
    for document in documents:
        counts['documents'] += 1
        for line, target in links((root / document).read_text(encoding='utf8')):
            try:
                parsed = urlsplit(target)
            except ValueError:
                broken.append(dict(document=document, line=line, target=target, reason='invalid_url'))
                continue
            if parsed.scheme or parsed.netloc:
                counts['external'] += 1
                continue
            if parsed.fragment:
                counts['fragments'] += 1
            if not parsed.path:
                continue
            counts['local'] += 1
            path = unquote(parsed.path)
            dest = ((root / path.lstrip('/')) if path.startswith('/') else
                    (root / document).parent / path).resolve()
            if not dest.is_relative_to(root) or not dest.exists():
                broken.append(dict(document=document, line=line, target=target))
    return dict(counts=counts, broken=broken, fragmentValidation='not_checked')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    if not (args.root / 'docs').is_dir():
        parser.error('Specification docs directory does not exist')
    documents = sorted(p.relative_to(args.root).as_posix() for p in (args.root / 'docs').rglob('*.md'))
    report = audit(args.root, documents)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(report['broken']))


if __name__ == '__main__':
    raise SystemExit(main())
