"""Measure local first-window HTTP latency for distinct 10k-line RTL files.

This measures the source endpoint only. Browser rendering and file indexing are excluded.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter
from types import SimpleNamespace
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
from source_index import Source, version, PAGE
from workbench_scale import summarize


def run(samples=30):
    if not 1 <= samples <= 100:
        raise ValueError("samples must be between 1 and 100")
    with TemporaryDirectory() as folder:
        root = Path(folder)
        sources = {}
        for i in range(samples):
            path = root / f"source_{i}.sv"
            with path.open("wb") as stream:
                stream.write(f"module sample_{i};\n".encode())
                stream.write(b"  assign value = signal & mask;\n" * 9998)
                stream.write(b"endmodule\n")
            sources[f"ART-{i}"] = Source(path, version(path.stat()))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = root
            server.task_cache = root / "jobs.db"
            server.state = serve.State(server)
            server.state.versions = (SimpleNamespace(sources=sources),)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def measure():
                    values = []
                    for key, source in sources.items():
                        url = f"http://127.0.0.1:{server.server_port}/api/lines/{key}/{source.hash}/1"
                        started = perf_counter()
                        with urlopen(url, timeout=10) as response:
                            data = json.load(response)
                        values.append((perf_counter() - started) * 1000)
                        if len(data) != PAGE or not data[0].startswith("module sample_"):
                            raise AssertionError("Unexpected source window")
                    return summarize(values)
                cold, warm = measure(), measure()
            finally:
                server.shutdown()
                thread.join(timeout=5)
    return {"measuredAtUtc": datetime.now(timezone.utc).isoformat(),
            "platform": platform.platform(), "python": platform.python_version(), "linesPerFile": 10000,
            "firstWindow": cold, "cachedWindow": warm,
            "scope": "Local HTTP and JSON decode; indexing, browser and OS cold-cache guarantees excluded"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    output = json.dumps(run(args.samples), indent=2) + "\n"
    if args.report:
        args.report.write_text(output, encoding="utf8")
    print(output, end="")
