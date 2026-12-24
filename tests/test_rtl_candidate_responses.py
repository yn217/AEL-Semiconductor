"""#115: every real response shape of GET /api/v1/rtl-candidates (search, signal trace, requirement trace) satisfies the schema."""
import json
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve

API = json.loads((ROOT / "contracts" / "api" / "openapi.json").read_text(encoding="utf8"))
PATH = "/api/v1/rtl-candidates"
BASE = "artifact=ART-RTL&module=sync_fifo"


def schema():
    value = API["paths"][PATH]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    return Draft202012Validator(dict(value, components=API["components"]))


class RtlCandidateResponses(unittest.TestCase):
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

    def get(self, query):
        url = f"{self.base}{PATH}?snapshot={self.model.snapshot_id}&{query}"
        try:
            with urlopen(Request(url, headers={"X-SAEL-Session": self.state.token}), timeout=30) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_deferred_candidate_checks_are_index_bound_and_paged(self):
        status, page = self.get(f"{BASE}&requirement=REQ-FIFO-002&deferChecks=1")
        self.assertEqual(status, 200, page)
        self.assertTrue(page["checksDeferred"])
        self.assertEqual(list(schema().iter_errors(page)), [])
        group = next(g for g in page["groups"] if g["mode"] == "write" and g["signal"] == "rd_accept")
        candidate = group["candidates"][0]
        self.assertNotIn("checks", candidate)
        query = (f"{BASE}&requirement=REQ-FIFO-002&checkSignal=rd_accept"
                 f"&checkStart={candidate['byteStart']}&checkEnd={candidate['byteEnd']}")
        status, checks = self.get(query + "&checkOffset=0")
        self.assertEqual(status, 200, checks)
        self.assertEqual(list(schema().iter_errors(checks)), [])
        self.assertTrue(checks["checks"])
        self.assertIsNone(checks["nextOffset"])
        status, checks = self.get(query + "&checkOffset=1")
        self.assertEqual((status, checks["checks"], checks["nextOffset"]), (200, [], None))
        status, _ = self.get(query.replace(f"checkStart={candidate['byteStart']}",
                                          f"checkStart={candidate['byteStart'] + 1}"))
        self.assertEqual(status, 409)
        status, condition = self.get(f"{BASE}&requirement=REQ-FIFO-002&condition=AC-01")
        self.assertEqual(status, 200, condition)
        self.assertEqual(list(schema().iter_errors(condition)), [])

    def test_all_five_modes_and_the_requirement_trace_match_the_schema(self):
        check, kinds = schema(), set()
        for query in (f"{BASE}&symbol=wr_en&mode={mode}" for mode in ("write", "read", "control", "upstream", "downstream")) \
                or ():
            status, body = self.get(query)
            self.assertEqual(status, 200, body)
            self.assertEqual(list(check.iter_errors(body)), [], (query, body))
            kinds.add("search" if "candidates" in body else "trace")
        status, body = self.get(f"{BASE}&requirement=REQ-FIFO-001")
        self.assertEqual(status, 200, body)
        self.assertEqual(list(check.iter_errors(body)), [], body)
        self.assertEqual(kinds, {"search", "trace"})
        self.assertTrue(any(group["candidates"] for group in body["groups"]))        # a populated candidate is validated too

    def test_populated_candidates_and_edges_are_present_so_item_schemas_are_exercised(self):
        status, body = self.get(f"{BASE}&symbol=wr_en&mode=read")
        self.assertTrue(body["candidates"])
        status, trace = self.get(f"{BASE}&symbol=wr_en&mode=downstream")
        self.assertTrue(trace["edges"])

    def test_the_schema_rejects_wrong_shapes(self):
        check = schema()
        status, body = self.get(f"{BASE}&symbol=wr_en&mode=read")
        status, trace = self.get(f"{BASE}&symbol=wr_en&mode=downstream")
        bad_candidate = dict(body["candidates"][0], span={"startLine": "1"})
        for bad in ({**body, "total": "1"}, {**body, "candidates": [bad_candidate]}, {k: v for k, v in body.items() if k != "evidence"},
                    {**trace, "direction": "sideways"}, {**trace, "edges": [dict(trace["edges"][0], depth="1")]}, {}):
            self.assertTrue(list(check.iter_errors(bad)), bad)


if __name__ == "__main__":
    unittest.main()
