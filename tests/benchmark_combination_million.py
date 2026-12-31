"""Opt-in, isolated #198 benchmark. No project or production database writes.

Evaluates the real combination core in bounded chunks, then measures a local
HTTP window and the planner's actual result-table renderer. The HTTP probe
does not exercise durable generation or the complete Workbench. Use
--channel msedge for installed Edge.
"""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import platform
import random
import subprocess
import sys
from threading import Thread
from time import perf_counter
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sael.combination import condition_combination as cc
from benchmark_formal_workbench import rss_bytes

PAGE = b'''<!doctype html><meta charset="utf-8"><title>Combination scale probe</title>
<table><thead></thead><tbody></tbody></table><section></section>
<script type="module">
import {renderCombinationRows} from '/combination-result-table.mjs';
import {verifyScaleRow} from '/combination-scale-oracle.mjs';
window.renderCombinationRows=renderCombinationRows;
window.verifyScaleRow=verifyScaleRow;
</script>'''
CHUNK = 1000


def configuration(seed):
    names = [f'd{i}' for i in range(6)]
    random.Random(seed).shuffle(names)
    domains = [dict(id=n, type='values', values=list(range(10))) for n in names]
    guard = {'and': [{'eq': [names[0], 1]}, {'eq': [names[1], 2]}]}
    requirements = [dict(id='R1', guard=guard, effects={'out': 1})]
    return domains, requirements


def evaluate_window(domains, requirements, start, size):
    chunk = cc.exhaustive_chunk(domains, start, size)
    return cc.evaluate_rows(chunk['rows'], requirements, ['out'])


def summary(values):
    if not values:
        return None
    ordered = sorted(values)
    return dict(samples=len(values), p50Ms=ordered[math.ceil(.5 * len(values)) - 1],
                p95Ms=ordered[math.ceil(.95 * len(values)) - 1], maxMs=ordered[-1])


def verify_rows(domains, rows, offset, size):
    """Independent mixed-radix oracle for the fixed benchmark fixture."""
    errors = []
    names = [d['id'] for d in domains]
    if len(rows) != size:
        errors.append(dict(offset=offset, reason='row_count', actual=len(rows), expected=size))
    for i, row in enumerate(rows):
        ordinal = offset + i
        n, assignments = ordinal, {}
        for domain in reversed(domains):
            n, digit = divmod(n, 10)
            assignments[domain['id']] = digit
        defined = assignments[names[0]] == 1 and assignments[names[1]] == 2
        state = 'DEFINED' if defined else 'UNDEFINED_CANDIDATE'
        expected = dict(index=ordinal, assignments=assignments, rowState=state,
                        reachability='UNTESTED', reviewState='PENDING', excludedBy=[],
                        outputs=[dict(target='out', matchedRequirementRefs=['R1'] if defined else [],
                                      unresolvedReferences=[], definitionState=state, value=1 if defined else None)])
        if row != expected:
            errors.append(dict(offset=ordinal, reason='row_mismatch'))
            if len(errors) >= 10:
                break
    return errors


def core_measure(domains, requirements, count):
    start = perf_counter()
    defined = processed = 0
    samples, errors = [], []
    oracle_ms = 0
    initial_peak = rss_bytes()
    for offset in range(0, count, CHUNK):
        tick = perf_counter()
        rows = evaluate_window(domains, requirements, offset, min(CHUNK, count - offset))
        samples.append((perf_counter() - tick) * 1000)
        oracle_start = perf_counter()
        errors.extend(verify_rows(domains, rows, offset, min(CHUNK, count - offset)))
        oracle_ms += (perf_counter() - oracle_start) * 1000
        processed += len(rows)
        defined += sum(r['rowState'] == 'DEFINED' for r in rows)
        if errors:
            errors = errors[:10]
            break
    # Mixed-radix digits of the first two decimal variables, independently counted.
    expected = sum(max(0, min(count - prefix * 10000, 10000)) for prefix in (12,) if prefix * 10000 < count)
    return dict(elapsedMs=(perf_counter() - start) * 1000, evaluationMs=sum(samples),
                oracleMs=oracle_ms, oracleErrors=errors, chunkMs=summary(samples), rawChunkMs=samples, processed=processed,
                defined=defined, expectedDefined=expected, correct=not errors and processed == count and defined == expected,
                initialProcessPeakRssBytes=initial_peak, peakCoreRssBytes=rss_bytes(),
                rssScope='OS process lifetime including imports and oracle')


def make_handler(domains, requirements, count):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == '/':
                body, mime = PAGE, 'text/html; charset=utf-8'
            elif url.path == '/combination-result-table.mjs':
                body = (ROOT / 'viewer/services/combination-result-table.mjs').read_bytes()
                mime = 'text/javascript; charset=utf-8'
            elif url.path == '/combination-scale-oracle.mjs':
                body = (ROOT / 'tests/combination_scale_oracle.mjs').read_bytes()
                mime = 'text/javascript; charset=utf-8'
            elif url.path == '/window':
                try:
                    query = parse_qs(url.query)
                    offset = int(query['offset'][0])
                    if not 0 <= offset < count:
                        raise ValueError('offset')
                    started = perf_counter()
                    rows = evaluate_window(domains, requirements, offset, min(50, count - offset))
                    core_ms = (perf_counter() - started) * 1000
                    body = json.dumps(dict(rows=rows, coreMs=core_ms,
                        domains=[d['id'] for d in domains], targets=['out'],
                        requirements={r['id']: dict(r, evidenceRefs=[]) for r in requirements},
                        evidence={})).encode()
                    mime = 'application/json'
                except (ValueError, KeyError):
                    self.send_error(400)
                    return
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)
    return Handler


def browser_measure(domains, requirements, count, samples, channel):
    from playwright.sync_api import sync_playwright
    with ThreadingHTTPServer(('127.0.0.1', 0), make_handler(domains, requirements, count)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, args=['--enable-precise-memory-info'],
                    **({'channel': channel} if channel else {}))
                try:
                    page = browser.new_page(viewport=dict(width=1920, height=1080))
                    page.goto(f'http://127.0.0.1:{server.server_port}/')
                    page.wait_for_function("typeof window.renderCombinationRows === 'function' && typeof window.verifyScaleRow === 'function'")
                    cdp = page.context.new_cdp_session(page)
                    before = cdp.send('Runtime.getHeapUsage')
                    raw = page.evaluate('''async ({count,samples}) => {
                      const results={firstPass:[],revisit:[],failures:[]};
                      for(const phase of ['firstPass','revisit']) for(let i=0;i<samples;i++) {
                        const offset=Math.floor(i*Math.max(0,count-50)/Math.max(1,samples-1));
                        try {
                          const start=performance.now();
                          const response=await fetch('/window?offset='+offset,{cache:'no-store',signal:AbortSignal.timeout(30000)});
                          if(!response.ok)throw Error('HTTP '+response.status);
                          const data=await response.json(), received=performance.now();
                          window.renderCombinationRows({head:document.querySelector('thead'),
                            body:document.querySelector('tbody'),detail:document.querySelector('section')},data);
                          const rows=document.querySelectorAll('tbody tr');
                          if(rows.length!==Math.min(50,count-offset)||rows.length!==data.rows.length)throw Error('rendered row count mismatch');
                          if(rows.length)rows[0].querySelector('button').click();
                          await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
                          const painted=performance.now();
                          for(let j=0;j<rows.length;j++){
                            const expected=window.verifyScaleRow(data.rows[j],data.domains,offset+j);
                            const actual=[...rows[j].cells].map(c=>c.textContent);
                            if(actual.join('|')!==[String(offset+j),...expected].join('|'))throw Error('rendered values mismatch');
                          }
                          if(rows.length){
                            const detail=JSON.parse(document.querySelector('section pre').textContent);
                            window.verifyScaleRow(detail,data.domains,offset);
                          }
                          results[phase].push({offset,coreMs:data.coreMs,httpAndDecodeMs:received-start,
                            httpOverheadMs:Math.max(0,received-start-data.coreMs),
                            renderMs:painted-received,totalMs:painted-start,rows:rows.length,
                            heapBytes:performance.memory?.usedJSHeapSize??null});
                        } catch(error) {results.failures.push({phase,offset,error:String(error)})}
                      }
                      return results;
                    }''', dict(count=count, samples=samples))
                    after = cdp.send('Runtime.getHeapUsage')
                    return dict(browser=browser.version, channel=channel, viewport=[1920, 1080],
                                scope='real core and planner table renderer through a local HTTP probe; '
                                      'durable generation and full Workbench navigation not measured',
                                cacheMode='distinct windows then revisit; HTTP no-store; OS cache not cleared',
                                raw=raw, heapBefore=before, heapAfter=after,
                                peakSampledJsHeapBytes=max((s['heapBytes'] for phase in ('firstPass', 'revisit')
                                    for s in raw[phase] if s['heapBytes'] is not None), default=None),
                                summary={phase: {key: summary([s[key] for s in raw[phase]])
                                                  for key in ('coreMs', 'httpAndDecodeMs', 'httpOverheadMs', 'renderMs', 'totalMs')}
                                         for phase in ('firstPass', 'revisit')})
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--count', type=int, default=1_000_000)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--samples', type=int, default=30)
    parser.add_argument('--channel')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    if not 1 <= args.count <= 1_000_000 or not 2 <= args.samples <= 100:
        parser.error('count must be 1..1000000 and samples 2..100')
    domains, requirements = configuration(args.seed)
    core = core_measure(domains, requirements, args.count)
    try:
        browser = browser_measure(domains, requirements, args.count, args.samples, args.channel)
    except Exception as error:
        browser = dict(raw=dict(failures=[dict(error=str(error))]), status='unavailable')
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=False)
    hashes = {name: hashlib.sha256(Path(path).read_bytes()).hexdigest() for name, path in
              [('benchmark', __file__), ('combinationCore', cc.__file__),
               ('browserOracle', ROOT / 'tests/combination_scale_oracle.mjs'),
               ('plannerRenderer', ROOT / 'viewer/services/combination-result-table.mjs'),
               ('plannerWorkbench', ROOT / 'viewer/services/planner-workbench.mjs')]}
    report = dict(seed=args.seed, count=args.count, os=platform.platform(), python=platform.python_version(),
                  cpuCount=os.cpu_count(), sourceSha256=hashes,
                  commit=head.stdout.strip() if head.returncode == 0 else None, core=core, browser=browser,
                  status='measured' if core['correct'] and not browser['raw']['failures'] else 'incomplete',
                  realSoc='not_measured', windowsAcceptance='not_assessed')
    result = json.dumps(report, indent=2)
    if args.report:
        with args.report.open('x', encoding='utf8') as stream:
            stream.write(result + '\n')
    print(result)
    return int(report['status'] != 'measured')


if __name__ == '__main__':
    sys.exit(main())
