"""#64 / PRD-013 / AT-014: the browser matrix (viewer matrix-data.js, used for small snapshots) must flag the same
rows as the server MatrixIndex for the same project. The browser side runs under node on the exact records the
server publishes to the browser."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evidence
import model_loader
import serve
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_matrix_coverage_http import matrix_server
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_matrix_mixed_states_http import build as build_mixed, NOTRUN_OB, FAIL_OB, PASS_OB, NA_OB, UNDECIDED_OB

MATRIX_DATA = (ROOT / "viewer" / "features" / "trace-graph" / "matrix-data.js").as_uri()
NODE_SCRIPT = """
const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
const {records, profile} = JSON.parse(Buffer.concat(chunks).toString('utf8'));
const {matrixQuery} = await import(process.argv[1]);
const page = matrixQuery(records, profile)({term: '', flag: '', start: 0, size: 100000, ticket: 1});
console.log(JSON.stringify(page.items.map(r => ({
  req: r.req.id, ac: r.ac.id, ob: r.ob ? r.ob.id : null, flags: [...r.flags].sort()
}))));
"""


def browser_flags(model):
    payload = json.dumps({"records": list(serve.display_records(model)), "profile": model.profile}, ensure_ascii=False)
    done = subprocess.run(["node", "--input-type=module", "-e", NODE_SCRIPT, MATRIX_DATA], input=payload.encode("utf-8"),
                          capture_output=True, check=True, timeout=120)
    return {(r["req"], r["ac"], r["ob"]): r["flags"] for r in json.loads(done.stdout)}


def server_flags(model):
    with matrix_server(model) as get:
        items, start = [], 0
        while True:
            page = get("matrix", start=start, size=100)
            items += page["items"]
            start += len(page["items"])
            if not page["items"] or start >= page["total"]:
                break
    return {(r["req"]["id"], r["ac"]["id"], r["ob"]["id"] if r["ob"] else None): sorted(r["flags"]) for r in items}


def build_single(directory, *, demo):
    project = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(directory) / "single")
    sidecar = project / ".sael"
    log = b"CP-03 pass: test fixture only\n"
    (project / "verif" / "single.log").write_bytes(log)
    artifact = dict(schemaVersion=1, kind="Artifact", id="ART-SINGLE-LOG", title="Single fixture log", revision=1,
                    lifecycle="draft", owner="fixture", artifactKind="log", path="verif/single.log",
                    contentHash=hashlib.sha256(log).hexdigest(), profiles=["default"])
    (sidecar / "artifacts" / "ART-SINGLE-LOG.json").write_text(json.dumps(artifact), encoding="utf-8")
    model = model_loader.load(project)
    inputs = dict(evidence.input_digests(model), commandDigest="0" * 64)
    if not demo:
        inputs["rtlDigest"] = "f" * 64
    run = dict(kind="EvidenceRun", schemaVersion=1, id="EV-SINGLE", revision=1, runId="run-single", title="Single",
               owner="fixture", lifecycle="draft", profileId="default", tool=dict(name="fixture", version="1.0"), seed=1,
               startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z",
               provenance="synthetic" if demo else "imported", artifacts=["ART-SINGLE-LOG"],
               results=[dict(patternId="VP-FIFO-003-01", checkpointId="CP-03", artifactId="ART-SINGLE-LOG",
                             reason="single fixture", status="pass")],
               inputs=inputs)
    manifest = Path(directory) / "single-manifest.json"
    manifest.write_text(json.dumps(run), encoding="utf-8")
    evidence.import_manifest(model, manifest, False)
    model = model_loader.load(project)
    assert model.runs["EV-SINGLE"] == ("demo" if demo else "stale"), model.runs
    return model


class BrowserMatrixParity(unittest.TestCase):
    def assertParity(self, model):
        server, browser = server_flags(model), browser_flags(model)
        self.assertEqual(set(server), set(browser))
        for key in server:
            self.assertEqual(browser[key], server[key], key)
        return server, browser

    def test_mixed_states_match_server_for_every_row(self):
        with tempfile.TemporaryDirectory() as directory:
            model = model_loader.load(build_mixed(directory))
            server, browser = self.assertParity(model)
            by_ob = {key[2]: flags for key, flags in browser.items() if key[2]}
            self.assertIn("FAIL 記録", by_ob[FAIL_OB])
            self.assertNotIn("未実施", by_ob[FAIL_OB])
            self.assertIn("未実施", by_ob[NOTRUN_OB])
            self.assertIn("適用未決", by_ob[UNDECIDED_OB])
            self.assertIn("対象外・承認済み", by_ob[NA_OB])
            self.assertIn("証跡不足", by_ob[UNDECIDED_OB])
            self.assertNotIn("未実施", by_ob[PASS_OB])

    def test_stale_pass_only_is_not_run_on_both_sides(self):
        with tempfile.TemporaryDirectory() as directory:
            server, browser = self.assertParity(build_single(directory, demo=False))
            key = next(k for k in browser if k[2] == NOTRUN_OB)
            self.assertIn("未実施", browser[key])
            self.assertIn("未実施", server[key])

    def test_demo_pass_only_is_not_run_on_both_sides(self):
        with tempfile.TemporaryDirectory() as directory:
            server, browser = self.assertParity(build_single(directory, demo=True))
            key = next(k for k in browser if k[2] == NOTRUN_OB)
            self.assertIn("未実施", browser[key])
            self.assertIn("未実施", server[key])
            self.assertIn("DEMO", browser[key])
            self.assertIn("DEMO", server[key])


if __name__ == "__main__":
    unittest.main()
