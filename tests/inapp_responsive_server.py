"""Serve a same-origin responsive layout probe without launching a browser."""
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


class ResponsiveHandler(serve.Handler):
    def send_header(self, keyword, value):
        if keyword == 'Content-Security-Policy':
            value = value.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
        return super().send_header(keyword, value)

    def respond(self):
        path = urlsplit(self.path).path
        if path == '/bootstrap.js':
            bootstrap = (ROOT / 'viewer/bootstrap.js').read_bytes()
            return self.send(bootstrap + b"\nif(location.search==='?responsiveProbe=1') import('/__responsive.mjs');\n", mime='text/javascript')
        if path == '/__responsive.mjs':
            return self.send((ROOT / 'tests/inapp_responsive_probe.mjs').read_bytes(), mime='text/javascript')
        return super().respond()


def main():
    with serve.ThreadingHTTPServer(('127.0.0.1', 8767), ResponsiveHandler) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        print('http://127.0.0.1:8767/?responsiveProbe=1', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
