"""#115: the real response of a candidate save route (patterns/save) satisfies the documented schema; draft only."""
import json
import shutil
import sys
import tempfile
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import model_loader
import serve
from task_router import ProviderSpec
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[2] / "tests"))
from unit.test_pattern_task import LocalPatternProvider

API = json.loads((ROOT / "contracts" / "api" / "openapi.json").read_text(encoding="utf8"))
PATHS = ("/api/v1/tasks/patterns/save", "/api/v1/tasks/requirements/save", "/api/v1/tasks/checkpoints/save")


def validator(path):
    schema = API["paths"][path]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    return Draft202012Validator(dict(schema, components=API["components"]))


class SaveRouteResponses(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        project = shutil.copytree(ROOT / "examples/sync_fifo", Path(self.tmp.name) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        provider = LocalPatternProvider()
        self.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
            task_providers=(ProviderSpec("MODEL-B", provider.model_id, frozenset({"propose_pattern"}), 500_000,
                                         frozenset({"internal"}), is_local=True),),
            task_adapters={"MODEL-B": provider}, external_send_enabled=False))
        self.model = self.state.publish(model_loader.load(project))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.project, self.server.state = self.state.project, self.state
        thread = Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close(), thread.join(timeout=2)))
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def post(self, path, body):
        headers = {"X-SAEL-Session": self.state.token, "Content-Type": "application/json",
                   "Origin": self.base, "X-SAEL-Confirm": "yes"}
        request = Request(self.base + path, data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            with urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_pattern_save_response_matches_schema_and_stays_a_draft(self):
        snap = self.model.snapshot_id
        status, plan = self.post("/api/v1/tasks/patterns/plan",
            {"snapshotId": snap, "requirementIds": ["REQ-FIFO-001"], "externalAllowed": False})
        status, job = self.post("/api/v1/tasks/patterns/execute", {"taskId": plan["data"]["taskId"], "snapshotId": snap})
        job_id = job["data"]["jobId"]
        end = time.monotonic() + 10
        while self.state.task_jobs[job_id]["state"] not in {"completed", "failed"}:
            self.assertLess(time.monotonic(), end)
            time.sleep(0.01)
        candidate = self.state.task_jobs[job_id]["data"]["proposals"][0]
        status, body = self.post("/api/v1/tasks/patterns/save", {"taskId": plan["data"]["taskId"], "snapshotId": snap,
            "patternId": candidate["id"], "reason": "候補と要求条件の対応を確認した"})
        self.assertEqual(status, 200, body)
        self.assertEqual(list(validator("/api/v1/tasks/patterns/save").iter_errors(body)), [])
        self.assertEqual(body["data"]["data"]["recordId"], candidate["id"])
        self.assertNotEqual(body["data"]["data"]["newSnapshotId"], snap)               # saving publishes a new snapshot
        self.assertEqual(self.state.versions[0].records[candidate["id"]]["lifecycle"], "draft")

    def test_the_schema_rejects_missing_nesting_and_wrong_types(self):
        good = {"snapshotId": "s", "profileId": "p", "data": {"snapshotId": "s", "profileId": "p",
                "data": {"recordId": "R", "newSnapshotId": "n"}}, "diagnostics": [], "nextCursor": None}
        for path in PATHS:
            check = validator(path)
            self.assertEqual(list(check.iter_errors(good)), [])
            for bad in ({**good, "data": {"recordId": "R", "newSnapshotId": "n"}},
                        {**good, "data": {**good["data"], "data": {"recordId": 3, "newSnapshotId": "n"}}},
                        {k: v for k, v in good.items() if k != "profileId"}):
                self.assertTrue(list(check.iter_errors(bad)), (path, bad))


if __name__ == "__main__":
    unittest.main()
