"""Focused local HTTP contract for the verification planning workflow."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve


class PlanHTTP(unittest.TestCase):
    def test_local_workflow(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "project"
            shutil.copytree(ROOT / "examples/sync_fifo", project,
                            ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "__pycache__"))
            class QuietHandler(serve.Handler):
                def log_message(self, *_args):
                    pass

            server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
            server.project, server.profile = project, None
            server.task_cache = Path(temp) / "tasks.sqlite"
            server.state = serve.State(server)
            model = server.state.publish(model_loader.load(project))
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            origin = f"http://127.0.0.1:{server.server_port}"
            headers = {"X-SAEL-Session": server.state.token, "Origin": origin}

            def get(route, **params):
                req = Request(origin + "/api/v1/" + route + "?" + urlencode(dict(
                    profile=model.profile, snapshot=model.snapshot_id, **params)), headers=headers)
                with urlopen(req, timeout=30) as response:
                    return json.load(response)["data"]

            def post(route, body):
                req = Request(origin + "/api/v1/" + route, data=json.dumps(body).encode(),
                    headers=dict(headers, **{"Content-Type": "application/json", "X-SAEL-Confirm": "yes"}))
                with urlopen(req, timeout=30) as response:
                    return json.load(response)["data"]

            try:
                for asset in ("verification-plan.mjs", "source-inventory.mjs"):
                    with urlopen(origin + "/" + asset, timeout=5) as response:
                        self.assertIn("javascript", response.headers["Content-Type"])
                        self.assertTrue(response.read())
                row = get("verification-plan", limit="1")["rows"][0]
                source_url = origin + "/api/browse/" + model.snapshot_id + "/trace-dock-sources/" + row["requirementId"]
                with urlopen(Request(source_url + "?start=0", headers=headers), timeout=10) as response:
                    sources = json.load(response)
                    self.assertEqual(sources["offset"], 0)
                    self.assertGreater(len(sources["items"]), 0)
                key = dict(requirementId=row["requirementId"], acceptanceId=row["acceptanceId"], viewpoint="BND")
                assessment = get("plan-assessment", requirement=key["requirementId"],
                                 acceptance=key["acceptanceId"], viewpoint="BND")
                refs = assessment["sourceAnchorRefs"][:1]
                self.assertTrue(refs)
                inventory = get("source-inventory", artifact="ART-SPEC", disposition="unprocessed", limit="1")
                self.assertTrue(all(u["disposition"] == "unprocessed" for u in inventory["units"]))
                context = dict(snapshotId=model.snapshot_id, **key)
                proposal = dict(context, sourceAnchorRefs=refs, axis="occupancy", lower="0", upper="2",
                                comparisons=[], boundaries=["1"])
                preview = post("integer-partition-preview", proposal)
                draft = post("partition-drafts", dict(proposal=proposal, scopeDigest=preview["scopeDigest"],
                                                      actor="author", reason="Boundary analysis"))
                self.assertEqual(draft["status"], "draft")
                post("partition-review", dict(context, scopeDigest=preview["scopeDigest"], decision="approved",
                                              actor="reviewer", reason="Checked specification"))
                scope = dict(context, scopeDigests=[preview["scopeDigest"]])
                self.assertEqual(post("partition-explore", dict(scope, start="0", limit=1))["total"], "3")
                frontier = post("partition-frontier", dict(scope, action="open", budget="3"))
                frontier = post("partition-frontier", dict(scope, action="advance", budget="3",
                                                         expectedNext=frontier["next"], limit=3))
                queue = get("partition-frontier", scope=frontier["scopeDigest"], limit="1")
                self.assertEqual(queue["rows"][0]["state"], "queued")
                target = dict(snapshotId=model.snapshot_id, scopeDigest=frontier["scopeDigest"], ordinal="0")
                post("partition-target-assessment", dict(target, action="propose", revision=0, actor="author",
                    reason="Specification", expected="Read remains inhibited", sourceAnchorRefs=refs))
                queue = get("partition-frontier", scope=frontier["scopeDigest"], limit="1")
                self.assertEqual(queue["rows"][0]["state"], "proposed")
                self.assertEqual(queue["counts"]["proposed"], 1)
                with self.assertRaises(HTTPError) as error:
                    post("partition-target-assessment", dict(target, action="review", revision=1,
                         actor="author", reason="Self review", decision="approved"))
                self.assertEqual(error.exception.code, 422)
                reviewed = post("partition-target-assessment", dict(target, action="review", revision=1,
                    actor="reviewer", reason="Checked source", decision="approved"))
                self.assertEqual(reviewed["state"], "approved")
                queue = get("partition-frontier", scope=frontier["scopeDigest"], start="0", limit="1")
                self.assertEqual(queue["counts"]["approved"], 1)
                with self.assertRaises(HTTPError) as error:
                    post("partition-target-assessment", dict(target, action="review", revision=1,
                         actor="reviewer", reason="Stale revision", decision="approved"))
                self.assertEqual(error.exception.code, 409)
                unauthorized = Request(origin + "/api/v1/verification-plan?" + urlencode(dict(
                    profile=model.profile, snapshot=model.snapshot_id)))
                with self.assertRaises(HTTPError) as error:
                    urlopen(unauthorized, timeout=5)
                self.assertEqual(error.exception.code, 401)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)
