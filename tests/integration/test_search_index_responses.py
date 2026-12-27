"""#115: real responses of GET /api/v1/global-source-search and /api/v1/index/jobs/{jobId} satisfy the documented schemas."""
import json
import sys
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
import model_loader
import serve

API = json.loads((ROOT / "contracts" / "api" / "openapi.json").read_text(encoding="utf8"))
SEARCH = "/api/v1/global-source-search"
JOB = "/api/v1/index/jobs/{jobId}"


def validator(path):
    schema = API["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    return Draft202012Validator(dict(schema, components=API["components"]))


class SearchAndIndexResponses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        project = ROOT / "examples/sync_fifo"
        cls.state = serve.State(SimpleNamespace(project=project, profile=None, server_port=8765,
                                                task_providers=(), task_adapters={}))
        cls.model = cls.state.publish(model_loader.load(project))

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.server.project, cls.server.state = cls.state.project, cls.state
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def get(self, path):
        try:
            with urlopen(Request(self.base + path, headers={"X-SAEL-Session": self.state.token}), timeout=30) as r:
                return r.status, json.loads(r.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def search(self, term, index=0, line=1, column=1):
        return self.get(f"{SEARCH}?snapshot={self.model.snapshot_id}&term={term}&index={index}&line={line}"
                        f"&column={column}&searchId={'a' * 32}")

    def test_global_search_pages_match_the_schema_for_hits_empty_and_next(self):
        check = validator(SEARCH)
        status, hit = self.search("fifo")
        self.assertEqual(status, 200, hit)
        self.assertEqual(list(check.iter_errors(hit)), [])
        self.assertTrue(hit["items"] and hit["file"] and hit["next"])
        self.assertIn(hit["file"]["artifactKind"], {"spec", "rtl", "sva", "checker", "coverage", "test", "uvm"})
        self.assertEqual(hit["file"]["artifactKind"], self.model.records[hit["file"]["id"]]["artifactKind"])
        status, empty = self.search("zzzznotfound")
        self.assertEqual(list(check.iter_errors(empty)), [])
        self.assertEqual((empty["file"], empty["items"], empty["next"]), (None, [], None))
        seen, cursor = 0, hit["next"]
        while cursor and seen < 20:                                                  # follow the cursor to the end
            status, page = self.search("fifo", cursor["index"], cursor["position"]["line"], cursor["position"]["column"])
            self.assertEqual(list(check.iter_errors(page)), [], page)
            cursor, seen = page["next"], seen + 1
        self.assertIsNone(cursor)

    def test_global_search_schema_rejects_wrong_shapes(self):
        check = validator(SEARCH)
        status, hit = self.search("fifo")
        for bad in ({**hit, "items": [{"line": "1", "column": 1, "preview": "x"}]}, {**hit, "next": {"index": 1}},
                    {**hit, "total": "4"}, {k: v for k, v in hit.items() if k != "file"}):
            self.assertTrue(list(check.iter_errors(bad)), bad)

    def test_index_job_status_matches_the_schema_through_its_lifecycle(self):
        check = validator(JOB)
        job_id = self.state._start_index_job(force=True)
        end = time.monotonic() + 60
        states = set()
        while True:
            status, body = self.get(f"/api/v1/index/jobs/{job_id}")
            self.assertEqual(status, 200, body)
            self.assertEqual(list(check.iter_errors(body)), [], body)
            states.add(body["data"]["state"])
            if body["data"]["state"] != "running":
                break
            self.assertLess(time.monotonic(), end)
            time.sleep(0.01)
        self.assertEqual(body["data"]["state"], "completed")
        self.assertIn("snapshotId", body["data"])
        status, body = self.get("/api/v1/index/jobs/INDEXJOB-NONE")
        self.assertEqual(status, 409)
        for bad in ({"data": {"jobId": "J", "state": "paused", "message": "m"}},
                    {"data": {"jobId": "J", "state": "running"}},
                    {"data": {"jobId": "J", "state": "running", "message": "m", "progress": {"phase": "x"}}}):
            self.assertTrue(list(check.iter_errors(bad)), bad)


if __name__ == "__main__":
    unittest.main()
