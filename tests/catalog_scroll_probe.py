"""Loopback-only catalog rendering probe with an indexed synthetic workload."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from browse import BrowseIndex


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--count', type=int, default=10000)
    parser.add_argument('--port', type=int, default=8798)
    parser.add_argument('--delay-ms', type=int, default=0, help='Simulated API latency')
    args = parser.parse_args()
    if not 0 <= args.delay_ms <= 2000:
        parser.error('delay must be between 0 and 2000 ms')
    if not 1 <= args.count <= 100000:
        parser.error('count must be between 1 and 100000')
    rows = [dict(id='REQ-PROBE', kind='Requirement', title='Probe', sourceAnchors=[])]
    rows.extend(dict(id=f'VP-{i:06}', kind='VerificationPattern', title=f'Pattern {i}',
                     method='simulation', lifecycle='draft', profiles=['default'],
                     requirements=['REQ-PROBE'], expected=[dict(id='CP-1', expected='check')])
                for i in range(args.count))
    index = BrowseIndex(rows)
    assets = {'/' + name: ROOT / 'viewer' / name for name in
              ('pattern-catalog.mjs', 'catalog-window.mjs', 'connection.mjs', 'style.css')}
    assets['/'] = ROOT / 'tests/catalog_scroll_probe.html'

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == '/api/browse/probe/pattern-catalog/REQ-PROBE':
                time.sleep(args.delay_ms / 1000)
                q = parse_qs(url.query)
                try:
                    page = index.pattern_catalog('REQ-PROBE', q.get('q', [''])[0],
                        q.get('sort', ['id'])[0], q.get('desc', ['0'])[0] == '1',
                        int(q.get('start', ['0'])[0]))
                    for item in page['items']:
                        item['verification'] = dict(profileApplicable=True, checkpointStates={'not_run': 1},
                                                    approvedImplementationLinks=0)
                    data, mime = json.dumps(page).encode(), 'application/json'
                except ValueError:
                    self.send_error(400)
                    return
            elif url.path in assets:
                data = assets[url.path].read_bytes()
                mime = ('text/javascript' if url.path.endswith('.mjs') else
                        'text/css' if url.path.endswith('.css') else 'text/html')
            else:
                self.send_error(404)
                return
            try:
                self.send_response(200)
                self.send_header('Content-Type', mime + '; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except ConnectionError:
                pass  # The viewport moved before the response was consumed.

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(('127.0.0.1', args.port), Handler) as server:
        print(f'http://127.0.0.1:{args.port}/ ({args.count} synthetic patterns)', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
