"""Extract explicitly named GUI acceptance test topics without inventing expectations."""
import hashlib
import json
import re
from functools import lru_cache

from sael.project.resources import RESOURCE_ROOT

SOURCE = RESOURCE_ROOT / 'contracts/gui-release-issue-sources.json'


def extract(issues):
    rows = []
    for issue in issues:
        number = issue['number']
        prefix = {666: 'OE', 668: 'PF', 670: 'UE', 671: 'AT', 672: 'MG'}[number]
        body = issue['body'].replace('\\n', '\n')
        lines = [line for line in body.splitlines() if prefix+'-T01' in line and 'T25' in line]
        if len(lines) != 1:
            raise ValueError('acceptance topic source is ambiguous')
        line = lines[0].split(prefix+'-T01', 1)[1].split('。', 1)[0]
        for index, part in enumerate(('T01'+line).split('、')):
            match = re.fullmatch(r'T(\d{2})(?:[〜～](\d{2}))?\s+(.+)', part.strip())
            if not match:
                raise ValueError('unrecognized acceptance topic')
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
