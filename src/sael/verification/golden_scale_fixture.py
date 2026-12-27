"""Resumable synthetic page fixture for performance measurements only."""
import hashlib
from security_confidentiality import check_relative_path
from ai_task_planner import digest


def generate(root, pages, seed=1):
    if type(pages) is not int or not 1 <= pages <= 2000 or type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("invalid fixture bounds")
    base = f".sael-workbench/golden-perf/{seed}-{pages}"
    chunks = []
    for start in range(0, pages, 50):
        path = check_relative_path(root, f"{base}/part-{start//50:03d}.md")
        lines = []
        for page in range(start, min(start+50, pages)):
            lines.append(f"# Page {page+1} instance IP_{page % 7}\n")
            lines.append(f"Reset policy refers to page {max(1, page-11)}.\n")
            for item in range(17):
                value = (seed + page * 17 + item) % 32
                lines.append(f"REQ-{page+1:04d}-{item:02d}: IP_{page % 7} limit {value}; "
                             f"exception reference page {min(pages, page+9)}.\n")
        raw = "".join(lines).encode("utf8")
        sha = hashlib.sha256(raw).hexdigest()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                raise ValueError("existing fixture chunk differs")
        else:
            with path.open("xb") as f:
                f.write(raw)
        chunks.append(dict(path=f"{base}/part-{start//50:03d}.md", sha256=sha))
    return dict(kind="PERFORMANCE_ONLY", pages=pages, seed=seed, chunks=chunks, digest=digest(chunks))
