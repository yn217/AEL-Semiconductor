"""Serve only the SV worker probe assets on loopback."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
ASSETS = {"/tests/sv_lex_pool_browser.html": ROOT / "tests/sv_lex_pool_browser.html"}
for name in ("sv-lex-jobs.mjs", "sv-lex.mjs", "sv-lex-worker.mjs"):
    ASSETS["/viewer/" + name] = ROOT / "viewer" / name


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = ASSETS.get(urlsplit(self.path).path)
        if path is None:
            self.send_error(404)
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript; charset=utf-8" if path.suffix == ".mjs"
                         else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8797), Handler) as server:
        print("http://127.0.0.1:8797/tests/sv_lex_pool_browser.html", flush=True)
        server.serve_forever()
