import sys
import tempfile
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from golden_scale_fixture import generate
from benchmark_formal_workbench import rss_bytes

for pages in (500, 1000, 2000):
    with tempfile.TemporaryDirectory() as tmp:
        start = time.perf_counter()
        result = generate(Path(tmp), pages, 7)
        elapsed = time.perf_counter() - start
        start = time.perf_counter()
        resumed = generate(Path(tmp), pages, 7)
        assert result["digest"] == resumed["digest"]
        print(f"{pages} pages: generate {elapsed:.3f}s, verify {time.perf_counter()-start:.3f}s, "
              f"RSS {rss_bytes()/1024**2:.1f} MiB, chunks {len(result['chunks'])}")
