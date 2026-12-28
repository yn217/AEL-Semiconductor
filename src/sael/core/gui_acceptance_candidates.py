"""Extract explicitly named GUI acceptance test topics without inventing expectations."""
import hashlib
import json
import re
from functools import lru_cache

from sael.project.resources import RESOURCE_ROOT

SOURCE = RESOURCE_ROOT / 'contracts/gui-acceptance-issue-sources.json'


def extract(issues):
    rows = []
    for issue in issues:
        number = issue['number']
        body = issue['body'].replace('\\n', '\n')
        if number == 644:
            matches = re.findall(r'SC-T(\d{2})[：:]([^\n]+)', body)
            if len(matches) != 20:
                raise ValueError('scenario acceptance source is incomplete')
            for ident, topic in matches:
                rows.append(dict(issue=number, id='SC-T'+ident, topic=topic.strip(),
                                 state='PROPOSED', expected=None, sourceUrl=issue['url']))
            continue
        lines = [line for line in body.splitlines() if re.search(r'[A-Z]+-T01', line)]
        if len(lines) != 1:
            raise ValueError('acceptance topic source is ambiguous')
        marker = re.search(r'([A-Z]+)-T01', lines[0])
        prefix = marker.group(1)
        line = lines[0][marker.start():].removeprefix(prefix+'-')
        for part in re.split('[、。]', line):
            if not part.strip():
                continue
            match = re.fullmatch(r'T?(\d{2})(?:[〜～](\d{2}))?\s+(.+)', part.strip())
            if not match:
                break  # Following prose is outside the numbered acceptance list.
            first, last, label = match.groups()
            ident = prefix+'-T'+first+('〜'+last if last else '')
            rows.append(dict(issue=number, id=ident, topic=label,
                             state='UNEXPANDED' if last else 'PROPOSED',
                             expected=None, sourceUrl=issue['url']))
    return rows


@lru_cache(maxsize=1)
def inventory():
    raw = SOURCE.read_bytes()
    return dict(sourceDigest=hashlib.sha256(raw).hexdigest(),
                candidates=extract(json.loads(raw.decode('utf-8-sig'))), approved=False)
