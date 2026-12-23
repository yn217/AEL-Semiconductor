"""Measure SEC-014 evidence ledger on synthetic 500/1000/2000-page scopes: index build, store save, search, DB size, peak RSS.

Synthetic fixture; no real specification. Search is the data-layer lookup (field and span queries); no browser is involved.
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
from source_evidence_links import build_ledger
from source_evidence_store import EvidenceStore

SECTIONS_PER_PAGE = 10
SECTION_LEN = 40


def fixture(pages):
    n = pages * SECTIONS_PER_PAGE
    text = ''.join(('S%07d' % i).ljust(SECTION_LEN, '.') for i in range(n))
    doc = dict(sourceId='SRC', digest='d', text=text, occurrences=['OCC'],
               pages={p: dict(width=600, height=800, coordinateSystem='PDF_BOTTOM_LEFT') for p in range(pages)})
    reqs = {'R%d' % i: dict(revision=1, fields={'/effect': dict(origin='EXPLICIT')}) for i in range(n)}
    secs, links = [], []
    for i in range(n):
        s, e = i * SECTION_LEN, (i + 1) * SECTION_LEN
        secs.append(dict(sectionId='S%d' % i, documentRevisionId='REV', occurrenceId='OCC', start=s, end=e))
        loc = dict(kind='TEXT_SPAN', start=s, end=e, offsetUnit='UNICODE_CODE_POINT')
        if i % 10 == 9:
            loc = dict(kind='PDF_BBOX', page=i // SECTIONS_PER_PAGE, bbox=[10, 10, 200, 100], coordinateSystem='PDF_BOTTOM_LEFT')
        links.append(dict(linkId='E%d' % i, requirementDraftId='R%d' % i, requirementRevision=1, fieldPath='/effect',
                          sourceId='SRC', occurrenceId='OCC', documentRevisionId='REV', locator=loc, quote=text[s:e],
                          role='PRIMARY', sourceDigest='d'))
    return {'documents': {'REV': doc}}, reqs, secs, links


def timed(fn):
    start = time.perf_counter()
    value = fn()
    return value, round(time.perf_counter() - start, 4)


def run(pages):
    man, reqs, secs, links = fixture(pages)
    out = dict(pages=pages, sections=len(secs), links=len(links))
    led, out['indexBuildSeconds'] = timed(lambda: build_ledger(links, man, reqs, secs))
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / 'evidence.db'
        store = EvidenceStore(path)
        _, out['storeCommitSeconds'] = timed(lambda: store.commit(links, led, 'bench', 'import', 0))
        step = max(1, len(secs) // 1000)
        probes = range(0, len(secs), step)

        def search():
            return sum(len(store.links_for_field('R%d' % i, '/effect')) + len(
                store.links_overlapping('REV', 'OCC', i * SECTION_LEN, (i + 1) * SECTION_LEN, SECTION_LEN)) for i in probes)
        hits, out['searchSeconds'] = timed(search)
        out.update(searchProbes=len(probes), searchHits=hits)
        store.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        store.close()
        out['storeBytes'] = path.stat().st_size
    out.update(unmappedSections=len(led['unmappedSections']), obligations=len(led['reviewObligations']),
               locationVerifiedRate=led['metrics']['locationVerifiedRate'], peakRssBytes=peak_rss_bytes())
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
