"""docs/57 9.4: snapshot-pinned functional coverage view API over real HTTP."""
from contextlib import contextmanager
from pathlib import Path
import copy
import hashlib
import json
import shutil
import sys
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import coverage_report
import model_loader
import serve

BINS = [("B%d%d" % (r, c), r, c) for r in range(3) for c in range(4)]


def payload(runs=("R1",), digest=None, hits=None):
    base = dict(
        definitions=[dict(id="CG", covergroupRef="CG", coverpointRefs=["CP"], crossRefs=["X"],
                          sampleEvent="@(posedge clk)", iffRef="rst_n", options={}, sourceAnchors=["A-1"])],
        bins=[dict(id=i, parentRef="X", kind="normal", rangeSpec="r" + i, wildcard=False, atLeast=1, weight=1,
                   sourceAnchors=["A-1"] if i != "B00" else []) for i, _, _ in BINS]
        + [dict(id="IG", parentRef="CP", kind="ignore", rangeSpec="x", wildcard=False, atLeast=1, weight=1,
                sourceAnchors=["A-2"])],
        measurements=[])
    digest = digest or coverage_report.functional_coverage_digest(base)
    hits = hits if hits is not None else {i: 1 for i, _, _ in BINS}
    for run in runs:
        for i, h in hits.items():
            base["measurements"].append(dict(runId=run, definitionDigest=digest, instanceRef="u0", binRef=i,
                                             hitCount=h, status="measured" if h is not None else "not_collected",
                                             toolMetricRefs=[]))
    out = copy.deepcopy(base)
    for b in out["bins"]:
        for i, r, c in BINS:
            if b["id"] == i:
                b["coord"] = [r, c]
    return out


@contextmanager
def project_with(data, profiles=None, raw=None):
    with tempfile.TemporaryDirectory() as directory:
        project = shutil.copytree(ROOT / "examples/sync_fifo", Path(directory) / "fifo",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        content = raw if raw is not None else json.dumps(data).encode()
        (project / "verif").mkdir(exist_ok=True)
        (project / "verif/fcov.json").write_bytes(content)
        probe = model_loader.load(project)
        artifact = dict(schemaVersion=1, kind="Artifact", id="ART-FCOV", title="fcov", revision=1,
                        lifecycle="draft", owner="fixture", artifactKind="coverage", path="verif/fcov.json",
                        contentHash=hashlib.sha256(content).hexdigest(), profiles=profiles or [probe.profile])
        (project / ".sael/artifacts/ART-FCOV.json").write_text(json.dumps(artifact), "utf8")
        yield project, model_loader.load(project)


@contextmanager
def serving(model):
    class Handler(serve.Handler):
        def log_message(self, *_args):
            pass

    with serve.WorkbenchHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.project, server.profile = model.root, model.profile
        server.state = serve.State(server)
        server.state.publish(model)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def get(**query):
            query.setdefault("artifact", "ART-FCOV")
            url = f"http://127.0.0.1:{server.server_port}/api/browse/{model.snapshot_id}/functional-coverage/view?" + urlencode(query)
            try:
                with urlopen(url, timeout=10) as response:
                    return response.status, json.load(response)
            except HTTPError as error:
                return error.code, json.load(error)

        try:
            yield get
        finally:
            server.shutdown()
            thread.join(timeout=5)


class FunctionalCoverageHTTPTest(unittest.TestCase):
    def test_happy_views_are_pinned_and_windowed(self):
        with project_with(payload()) as (_, model), serving(model) as get:
            status, groups = get(op="groups")
            self.assertEqual(status, 200)
            self.assertEqual((groups["snapshotId"], groups["profileId"], groups["artifactId"]),
                             (model.snapshot_id, model.profile, "ART-FCOV"))
            self.assertEqual(groups["covergroups"][0]["instances"], ["u0"])
            self.assertEqual(groups["covergroups"][0]["crossRefs"], ["X"])
            self.assertEqual(len(groups["definitionDigest"]), 64)
            _, table = get(op="bins", group="CG", instance="u0", size=5)
            self.assertEqual((table["table"]["total"], len(table["table"]["items"])), (13, 5))
            _, d = get(op="denominator", group="CG", instance="u0")
            self.assertEqual((d["denominator"]["denominator"], d["denominator"]["percent"]), (12, 100.0))
            self.assertEqual([e["binId"] for e in d["denominator"]["excluded"]], ["IG"])
            _, m = get(op="matrix", cross="X", instance="u0", row_start=1, row_size=1, col_start=2, col_size=2)
            self.assertEqual([(c["row"], c["col"]) for c in m["matrix"]["cells"]], [(1, 2), (1, 3)])
            self.assertEqual((m["matrix"]["rowCount"], m["matrix"]["colCount"], m["matrix"]["totalCells"]), (3, 4, 12))
            _, cell = get(op="cell", bin="B00", instance="u0")
            self.assertEqual((cell["cell"]["sampleEvent"], cell["cell"]["iffRef"], cell["cell"]["sourceMissing"]),
                             ("@(posedge clk)", "rst_n", True))
            self.assertEqual(get(op="cell", bin="B01", instance="u0")[1]["cell"]["sourceAnchors"], ["A-1"])

    def test_unmeasured_or_unknown_is_never_a_confirmed_rate(self):
        hits = {i: 1 for i, _, _ in BINS}
        hits["B01"] = None
        with project_with(payload(hits=hits)) as (_, model), serving(model) as get:
            _, d = get(op="denominator", group="CG", instance="u0")
            self.assertIsNone(d["denominator"]["percent"])
            self.assertEqual(d["denominator"]["unmeasured"], 1)
            self.assertEqual(get(op="cell", bin="B01", instance="u0")[1]["cell"]["state"], "not_collected")
            self.assertEqual(get(op="cell", bin="B00", instance="nope")[1]["cell"]["state"], "not_collected")

    def test_digest_mismatch_is_rejected_not_reused(self):
        with project_with(payload(digest="e" * 64)) as (_, model), serving(model) as get:
            _, groups = get(op="groups")
            self.assertEqual(len(groups["rejected"]), 12)
            self.assertEqual(get(op="cell", bin="B01", instance="u0")[1]["cell"]["state"], "not_collected")

    def test_invalid_windows_and_arguments(self):
        with project_with(payload()) as (_, model), serving(model) as get:
            for q in (dict(op="matrix", cross="X", instance="u0", row_size=0),
                      dict(op="matrix", cross="X", instance="u0", col_size=201),
                      dict(op="matrix", cross="NOPE", instance="u0"),
                      dict(op="matrix", cross="X"),
                      dict(op="bins", group="CG", instance="u0", size=201),
                      dict(op="bins", group="NOPE", instance="u0"),
                      dict(op="cell", bin="NOPE", instance="u0"),
                      dict(op="bogus"), dict(op="groups", extra="1"), dict(op="groups", run="x" * 201),
                      dict(op="matrix", cross="X", instance="u0", row_start="-1")):
                with self.subTest(q=q):
                    self.assertEqual(get(**q)[0], 400)

    def test_artifact_must_belong_to_profile_and_snapshot(self):
        with project_with(payload(), profiles=["other-profile"]) as (_, model), serving(model) as get:
            self.assertEqual(get(op="groups")[0], 404)
        with project_with(payload()) as (_, model), serving(model) as get:
            self.assertEqual(get(op="groups", artifact="ART-NOPE")[0], 404)
            self.assertEqual(get(op="groups", artifact="REQ-FIFO-003-A")[0], 404)

    def test_file_changed_after_snapshot_is_409(self):
        with project_with(payload()) as (project, model), serving(model) as get:
            (project / "verif/fcov.json").write_text("{}", "utf8")
            self.assertEqual(get(op="groups")[0], 409)

    def test_invalid_payloads_are_422(self):
        bad = payload()
        bad["bins"].append(copy.deepcopy(bad["bins"][0]))
        worse = payload()
        worse["bins"][0]["coord"] = [0]
        for data, raw in ((bad, None), (worse, None), (None, b"fifo_cg 3/4\n"), (None, b"[1]")):
            with self.subTest(raw=raw), project_with(data, raw=raw) as (_, model), serving(model) as get:
                self.assertEqual(get(op="groups")[0], 422)

    def test_multiple_runs_are_not_merged(self):
        with project_with(payload(runs=("R1", "R2"))) as (_, model), serving(model) as get:
            status, body = get(op="groups")
            self.assertEqual((status, body["details"]["runs"]), (409, ["R1", "R2"]))
            status, body = get(op="groups", run="R2")
            self.assertEqual((status, body["runId"]), (200, "R2"))
            self.assertEqual(get(op="groups", run="R9")[0], 400)

    def test_openapi_documents_route(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text("utf8"))
        route = spec["paths"]["/api/browse/{snapshot}/functional-coverage/view"]["get"]
        self.assertEqual({p["name"] for p in route["parameters"]} >= {"row_start", "row_size", "col_start", "col_size"}, True)


if __name__ == "__main__":
    unittest.main()
