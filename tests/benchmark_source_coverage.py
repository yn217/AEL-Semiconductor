"""Measure SEC-004 ledger on fixed 500/1000/2000-page synthetic scopes (aggregate, store load, first-view payload, filter, re-aggregate, peak RSS).

First display / filter response are measured as the data-layer work behind them (first 100-row page, filtered page); no browser is involved.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from benchmark_document_structure import peak_rss_bytes
import source_coverage_ledger as ledger
from source_coverage_store import SourceCoverageStore

PER_PAGE = 10


def fixture(pages):
    units = [dict(unitRef='P%d' % p, kind='pdf-page', sourceId='SRC', decomposition='PARTIAL' if p % 100 == 0 else 'COMPLETE',
                  elementCount=PER_PAGE) for p in range(pages)]
    entries = []
    for p in range(pages):
        for k in range(PER_PAGE):
            n = p * PER_PAGE + k
            state = 'FAILED' if n % 97 == 0 else 'PENDING' if n % 89 == 0 else 'COMPLETE'
            disp = 'EXTRACTED' if state == 'COMPLETE' and n % 3 else 'UNKNOWN'
            entries.append(dict(entryId='E%d' % n, sourceId='SRC', unitRef='P%d' % p, processingRole='PRIMARY', processingState=state,
                                disposition=disp, reviewState='APPROVED' if n % 5 == 0 else 'PENDING', attemptRefs=['A%d' % n],
                                requirementRefs=['R%d' % n] if disp == 'EXTRACTED' else []))
    return dict(coverageScopeId='COV', projectId='BENCH', snapshotId='S', profileId='p', inventoryDigest='i', decompositionDigest='d',
                policyVersion='c1', denominatorState='FIXED', documents=[dict(sourceId='SRC', registration='REGISTERED')],
                units=units, entries=entries)


def timed(fn):
    start = time.perf_counter()
    value = fn()
    return value, round(time.perf_counter() - start, 4)


def run(pages):
    scope = fixture(pages)
    out = dict(pages=pages, elements=len(scope['entries']))
    with TemporaryDirectory() as tmp:
        store = SourceCoverageStore(Path(tmp) / 'ledger.db')
        _, out['saveSeconds'] = timed(lambda: store.save_scope(scope, 'bench', 'benchmark'))
        agg, out['aggregateSeconds'] = timed(lambda: ledger.aggregate(scope))
        (_, first), out['firstDisplaySeconds'] = timed(lambda: (store.load_scope('COV'), ledger.filter_items(
            store.load_scope('COV'), ['FAILED', 'PENDING'], 0, 100)))
        filtered, out['filterSeconds'] = timed(lambda: ledger.filter_items(scope, ['FAILED'], 0, 100))
        store.update_entry('COV', 'E1', dict(reviewState='APPROVED'), 'bench', 'edit')
        again, out['reaggregateFromStoreSeconds'] = timed(lambda: store.aggregate('COV'))
        out.update(processingPercent=agg['sourceProcessing']['percent'], failedMatched=filtered['matched'],
                   storeConsistent=again['sourceProcessing']['numerator'] == agg['sourceProcessing']['numerator'],
                   denominatorState=agg['scope']['denominatorState'], peakRssBytes=peak_rss_bytes())
        store.close()
    return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--pages', type=int, nargs='*', default=[500, 1000, 2000])
    parser.add_argument('--child', type=int)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(run(args.child)))
    else:
        print(json.dumps([json.loads(subprocess.run([sys.executable, __file__, '--child', str(n)], check=True, capture_output=True,
                                                    text=True).stdout) for n in args.pages], indent=2))
