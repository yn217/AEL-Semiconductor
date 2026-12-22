from pathlib import Path
import sys
from urllib.parse import urlsplit
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve

class ProbeHandler(serve.Handler):
    def respond(self):
        path = urlsplit(self.path).path
        if path == "/app/bootstrap.js":
            script = (ROOT / "viewer/app/bootstrap.js").read_bytes()
            return self.send(script + b"\nif(location.search==='?aiLazyProbe=1') import('/__ai_lazy.mjs');\n", mime="text/javascript")
        if path == "/__ai_lazy.mjs":
            return self.send((ROOT / "tests/inapp_ai_lazy_probe.mjs").read_bytes(), mime="text/javascript")
        return super().respond()

if __name__ == "__main__":
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), ProbeHandler) as server:
        server.project = ROOT / "examples/sync_fifo"
        server.state = serve.State(server)
        server.state.refresh()
        print(f"http://127.0.0.1:{server.server_port}/?aiLazyProbe=1", flush=True)
        server.serve_forever()
