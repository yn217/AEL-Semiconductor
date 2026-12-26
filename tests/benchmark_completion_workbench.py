"""Manual SEC-026 import evaluation benchmark. No browser or external services."""
import hashlib
import tempfile
import time
from pathlib import Path

import completion_workbench as completion
import coverage_workbench as coverage


def run(count):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / ".sael" / "coverage").mkdir(parents=True)
        source = root / "spec.md"
        source.write_text("benchmark", encoding="utf8")
        scope = dict(coverageScopeId="scope", snapshotId="s", profileId="p", generation=1,
            storeVersion=1, denominatorState="FIXED", inventoryDigest="inventory", decompositionDigest="decomposition",
            documents=[dict(sourceId="d", revisionId="r", registration="REGISTERED",
                relativePath="spec.md", sha256=hashlib.sha256(source.read_bytes()).hexdigest())],
            units=[dict(unitRef=f"d:{i}", sourceId="d", decomposition="COMPLETE") for i in range(count)],
            entries=[dict(entryId=f"e:{i}:{j}", sourceId="d", unitRef=f"d:{i}", processingRole="PRIMARY",
                processingState="COMPLETE", inputDigest="x", resultInputDigest="x")
                for i in range(count) for j in range(10)])
        metrics = {}
        for g, f in (("GATE-003", "COV-002"), ("GATE-004", "COV-002")):
            sid = coverage.action(root, scope, "coverage-start", "a", "bench",
                                  dict(family=f, axis="PROCESSED"))["snapshotId"]
            while coverage.action(root, scope, "coverage-advance", "a", "bench", dict(snapshotId=sid))["status"] == "BUILDING":
                pass
            metrics[g] = [sid]
        policy = dict(stage="L0_IMPORT", revision="1", metrics=metrics)
        call = lambda op, actor="a", **p: completion.action(root, scope, op, actor, "bench", p)
        preview = call("completion-policy-preview", **policy)
        pid = call("completion-policy-save", policy=policy, previewDigest=preview["previewDigest"])["policyId"]
        review = call("completion-policy-review-preview", "b", policyId=pid)
        call("completion-policy-review", "b", policyId=pid, previewDigest=review["previewDigest"])
        start = time.perf_counter()
        result = call("completion-evaluate", policyId=pid)
        elapsed = time.perf_counter() - start
        source.write_text("changed", encoding="utf8")
        start = time.perf_counter()
        stale = call("completion-current", evaluationId=result["evaluationId"])
        drift = time.perf_counter() - start
        print(f"{count} units / {count*10} entries: evaluate {elapsed:.3f}s, drift {drift:.3f}s, "
              f"{result['report']['overall']} -> {stale['status']}")


if __name__ == "__main__":
    for size in (500, 1000, 2000):
        run(size)
