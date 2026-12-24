"""Serve a same-origin responsive layout probe without launching a browser."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


class ResponsiveHandler(serve.Handler):
    def do_POST(self):
        if self.path != '/__responsive/report' or not self.server.report:
            return self.error(403, 'Report recording disabled')
        if not self.authorize(write=True):
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 65536:
                raise ValueError('Invalid report size')
            report = json.loads(self.rfile.read(size))
            if (not isinstance(report, dict) or not isinstance(report.get('results'), list)
                    or len(report['results']) > 19):
                raise ValueError('Invalid report')
            from acceptance_audit import evidence_fingerprint
            report['sourceFingerprint'] = self.server.fingerprint
            report['sourceUnchanged'] = evidence_fingerprint() == self.server.fingerprint
            report['receivedAt'] = datetime.now(timezone.utc).isoformat()
            expected = {(w, h, zoom, theme) for w, h in ((1280, 720), (1920, 1080), (2560, 1440))
                        for zoom in (1, 1.25, 1.5) for theme in ('dark', 'light')}
            observed = set()
            for item in report['results']:
                if (isinstance(item, dict) and isinstance(item.get('window'), list)
                        and len(item['window']) == 2 and all(type(n) is int for n in item['window'])
                        and type(item.get('zoomEquivalent')) in (int, float)
                        and isinstance(item.get('theme'), str)):
                    observed.add((*item['window'], item.get('zoomEquivalent'), item.get('theme')))
            report['passed'] = report['sourceUnchanged'] and observed == expected and len(report['results']) == 18 and all(
                isinstance(item, dict) and item.get('passed') is True for item in report['results'])
            self.server.report.parent.mkdir(parents=True, exist_ok=True)
            self.server.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
            return self.send(b'{"received":true}')
        except (ValueError, UnicodeError):
            return self.error(400, 'Invalid report')

    def send_header(self, keyword, value):
        if keyword == 'Content-Security-Policy':
            value = value.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
        return super().send_header(keyword, value)

    def respond(self):
        path = urlsplit(self.path).path
        if path == '/app/bootstrap.js':
            bootstrap = (ROOT / 'viewer/app/bootstrap.js').read_bytes()
            return self.send(bootstrap + b"\nif(new URLSearchParams(location.search).has('responsiveProbe')) import('/__responsive.mjs');\n", mime='text/javascript')
        if path == '/__responsive.mjs':
            return self.send((ROOT / 'tests/inapp_responsive_probe.mjs').read_bytes(), mime='text/javascript')
        return super().respond()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', type=Path, help='Optional local output path')
    args = parser.parse_args()
    with serve.ThreadingHTTPServer(('127.0.0.1', 8767), ResponsiveHandler) as server:
        server.report = args.report
        if args.report:
            from acceptance_audit import evidence_fingerprint
            server.fingerprint = evidence_fingerprint()
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        print('http://127.0.0.1:8767/?responsiveProbe=1', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
