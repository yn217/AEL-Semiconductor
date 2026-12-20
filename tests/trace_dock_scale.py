"""Opt-in backward trace navigation benchmark; index construction excluded."""
import json
import sys
from itertools import islice
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from browse import BrowseIndex


def run(count=100_000):
    rows = [dict(id='REQ', kind='Requirement', sourceAnchors=[]),
            dict(id='ART', kind='Artifact', artifactKind='rtl', path='rtl.sv'),
            dict(id='ANC', kind='Anchor', valid=True, artifact='ART',
                 snapshot=dict(span=dict(startLine=1, endLine=1, startColumn=1, endColumn=2)))]
    rows.extend(dict(id=f'TR-{i}', kind='Trace', relation='implemented_by', reviewState='proposed',
                     **{'from': {'id': 'REQ'}, 'to': {'id': 'ART'}},
                     anchors=[dict(anchorId='ANC', role='guard')]) for i in range(count))
    index = BrowseIndex(rows)
    index.trace_dock_page('REQ', 0)
    index.trace_dock_page('REQ', max(0, count - 100))
    cursor = index.dock_cursors['REQ', 'all']
    samples = {'legacyScanMs': [], 'indexedMs': [], 'cachedMs': []}
    target = max(0, count - 200)
    for _ in range(3):
        cursor['pages'].clear()
        for name in samples:
            if name == 'indexedMs':
                cursor.update(iterator=None, position=0)
            start = perf_counter()
            if name == 'legacyScanMs':
                refs = ((trace, ref) for trace in index.implementation_review_links['REQ']
                        for ref in trace['anchors'])
                page = list(islice(refs, target, target + 100))
            else:
                page = index.trace_dock_page('REQ', target)['items']
            samples[name].append(round((perf_counter() - start) * 1000, 2))
            if len(page) != min(100, count - target):
                raise AssertionError('Unexpected page size')
    return dict(traces=count, scope='backward page; index and count excluded', **samples)


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
