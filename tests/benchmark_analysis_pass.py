"""SEC-016 synthetic multi-pass planning and persistence measurement."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmark_task_planner import peak_rss_bytes
from extraction_perspectives import common_library
from ip_perspective_packs import load_packs
from pass_workbench import make_policy
from planner_workbench import make_plan, persist


def run(pages):
    scope = dict(coverageScopeId="C", projectId="P", snapshotId="S", profileId="F", generation=1,
                 decompositionDigest="D", entries=[dict(occurrenceId=f"O{i}", processingRole="PRIMARY")
                                                    for i in range(pages)])
    metadata = {f"O{i}": dict(occurrenceId=f"O{i}", order=i, groupId=f"G{i}", tokens=800,
                              status="available", digest=f"H{i}") for i in range(pages)}
    packs, library = load_packs(), common_library()
    base, _ = make_plan(scope, metadata, None, packs, library)
    policy = make_policy(base, ["MODEL-A", "MODEL-B"], 2)["passes"]
    start = time.perf_counter()
    meta, shards = make_plan(scope, metadata, None, packs, library, passes=policy)
    planning = time.perf_counter() - start
    assert meta["expectedAssignments"] == base["expected"] * 2
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "plans.sqlite3"
        start = time.perf_counter()
        saved = persist(path, meta, shards)
        saving = time.perf_counter() - start
        assert saved["complete"]
        size = path.stat().st_size
    rss = peak_rss_bytes()
    print(f"pages={pages} obligations={base['expected']} assignments={meta['expectedAssignments']} "
          f"tasks={saved['tasks']} plan_s={planning:.2f} persist_s={saving:.2f} "
          f"db_MiB={size / 2**20:.1f} peak_rss_MiB={'n/a' if rss is None else f'{rss / 2**20:.1f}'}",
          flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        run(int(sys.argv[1]))
    else:
        for pages in (500, 1000, 2000):
            subprocess.run([sys.executable, __file__, str(pages)], check=True)
