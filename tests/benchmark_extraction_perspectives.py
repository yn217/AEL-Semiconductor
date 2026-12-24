"""Measure SEC-005 on fixed 500/1000/2000-page synthetic scopes: generation, check+aggregate, filtered denominator, UI response, peak RSS.

Assumptions (not measurements of real specs): 5 primary elements per page, 25 pages per chapter, 4 IPs, every 10th element
lacks PER-013. Each size runs in its own process so the peak RSS is not inherited from a smaller size. No threshold is set:
thresholds are approved after measurement.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import extraction_perspectives as E
from benchmark_document_structure import peak_rss_bytes

ELEMENTS_PER_PAGE, PAGES_PER_CHAPTER, IPS = 5, 25, 4
DISPOSITIONS = ('NO_REQUIREMENT', 'UNCERTAIN', 'NO_REQUIREMENT', 'CONFLICT')


def fixture(pages):
    return [dict(occurrenceId='OCC-%06d' % i, role='PRIMARY', chapter='CH-%03d' % (i // (ELEMENTS_PER_PAGE * PAGES_PER_CHAPTER)),
                 ip='IP-%d' % (i % IPS)) for i in range(pages * ELEMENTS_PER_PAGE)]


def results(occurrences, library):
    rows = []
    for i, o in enumerate(occurrences):
        for p in E.active_perspectives(library):
            pid = p['perspectiveId']
            if i % 10 == 0 and pid == 'PER-013':
                continue
            kind = DISPOSITIONS[(i + int(pid[4:])) % 4]
            row = dict(scopeId='S', occurrenceId=o['occurrenceId'], perspectiveId=pid, perspectiveRevision=1,
                       processingState='COMPLETE', disposition=kind, reviewState='PENDING', requirementRefs=[],
                       sourceEvidence=[], unresolvedReferences=[])
            if kind == 'NO_REQUIREMENT':
                row['reason'] = 'none'
            elif kind == 'UNCERTAIN':
                row['reason'] = 'unknown'
            else:
                row['sourceEvidence'] = [dict(quote='q', locatorRef='L')]
            rows.append(row)
    return rows


def timed(function):
    start = time.perf_counter()
    value = function()
    return value, time.perf_counter() - start


def run(pages):
    library = E.common_library()
    occurrences, t_fixture = timed(lambda: fixture(pages))
    rows, t_rows = timed(lambda: results(occurrences, library))
    checked, t_check = timed(lambda: E.check_results('S', occurrences, library, rows))
    summary, t_summary = timed(lambda: E.summarize('S', occurrences, library, checked))
    model, t_filter = timed(lambda: E.filtered_summary('S', occurrences, library, checked, chapters=['CH-001'], ips=['IP-1'],
                                                      states=['CONFLICT']))
    (page, html), t_ui = timed(lambda: (E.page_obligations('S', occurrences, library, cursor=0, limit=100),
                                        E.render_denominator_panel(model)))
    expected = len(occurrences) * 30
    ok = summary['expected'] == expected and summary['unprocessed'] == len(occurrences) // 10 + (len(occurrences) % 10 > 0) \
        and model['overall']['expected'] == expected and len(page['items']) == 100
    print(json.dumps(dict(pages=pages, elements=len(occurrences), obligations=expected, results=len(rows),
                          unprocessed=summary['unprocessed'], filteredExpected=model['filtered']['expected'],
                          matched=model['filtered']['matched'], htmlBytes=len(html), fixtureS=round(t_fixture, 3),
                          resultRowsS=round(t_rows, 3), checkS=round(t_check, 3), summarizeS=round(t_summary, 3),
                          filteredS=round(t_filter, 3), uiResponseS=round(t_ui, 4),
                          peakRssMiB=round(peak_rss_bytes() / 2**20, 1), consistent=ok)))
    return ok


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pages', type=int)
    args = parser.parse_args()
    if args.pages:
        sys.exit(0 if run(args.pages) else 1)
    for pages in (500, 1000, 2000):
        done = subprocess.run([sys.executable, __file__, '--pages', str(pages)])
        if done.returncode:
            sys.exit(done.returncode)


if __name__ == '__main__':
    main()
