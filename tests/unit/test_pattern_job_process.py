"""Exercise pattern job recovery across an actual server process termination."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import model_loader
import serve
from task_router import ProviderSpec
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[2] / "tests"))
from unit.test_pattern_task import LocalPatternProvider, approved_offline_policy


def child(project, cache, ready, log, mode):
    class Provider(LocalPatternProvider):
        def generate(self, task, assignment):
            context = json.loads(assignment.contexts[0][1])
            first = context["requirements"][0]["obligations"][0]["obligationId"]
            with open(log, "a", encoding="utf8") as stream:
                stream.write(first + "\n")
            if mode == "hold" and first.startswith("OB-SYN-"):
                while True:
                    time.sleep(1)
            return super().generate(task, assignment)

    class Handler(serve.Handler):
        def log_message(self, *_args):
            pass

    provider = Provider()
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.state = serve.State(SimpleNamespace(project=Path(project), profile=None, server_port=server.server_port,
        task_cache=Path(cache), task_providers=(ProviderSpec("MODEL-B", provider.model_id,
        frozenset({"propose_pattern"}), 500_000, frozenset({"internal"}), is_local=True),),
        task_adapters={"MODEL-B": provider}, external_send_enabled=False,
        ai_work_policy=approved_offline_policy()))
    server.project = server.state.project
    model = server.state.publish(model_loader.load(Path(project)))
    ready_path = Path(ready)
    temporary = ready_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(dict(port=server.server_port, token=server.state.token,
                                         snapshot=model.snapshot_id)), encoding="utf8")
    temporary.replace(ready_path)
    server.serve_forever()


class PatternProcessRecovery(unittest.TestCase):
    def test_restart_after_partial_progress(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = shutil.copytree(ROOT / "examples/sync_fifo", root / "project",
                                       ignore=shutil.ignore_patterns(".sael-cache"))
            directory = project / ".sael/obligations"
            template = json.loads((directory / "OB-001-01-01.json").read_text(encoding="utf8"))
            for index in range(120):
                item = dict(template, id=f"OB-SYN-{index:03}", condition=f"Synthetic recovery case {index}")
                (directory / (item["id"] + ".json")).write_text(json.dumps(item, ensure_ascii=False), encoding="utf8")
            process = None

            def start(mode):
                nonlocal process
                ready, log = root / (mode + ".ready"), root / (mode + ".log")
                process = subprocess.Popen([sys.executable, "-B", __file__, "--child", str(project),
                    str(root / "jobs.sqlite"), str(ready), str(log), mode])
                deadline = time.monotonic() + 30
                while not ready.exists():
                    self.assertIsNone(process.poll(), "server exited during startup")
                    self.assertLess(time.monotonic(), deadline, "server startup timed out")
                    time.sleep(.05)
                return json.loads(ready.read_text(encoding="utf8")), log

            def stop():
                nonlocal process
                if process is not None and process.poll() is None:
                    process.kill()
                    process.wait(timeout=10)
                process = None

            def request(info, path, body=None):
                base = f"http://127.0.0.1:{info['port']}"
                headers = {"X-SAEL-Session": info["token"], "Content-Type": "application/json",
                           "Origin": base, "X-SAEL-Confirm": "yes"}
                req = Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                              headers=headers)
                with urlopen(req, timeout=20) as response:
                    return json.load(response)["data"]

            def wait_job(info, job_id, predicate):
                path = f"/api/v1/jobs/{job_id}?snapshot={info['snapshot']}&profile=default"
                deadline = time.monotonic() + 30
                while True:
                    job = request(info, path)
                    if predicate(job):
                        return job
                    self.assertLess(time.monotonic(), deadline, str(job))
                    time.sleep(.05)

            try:
                info, first_log = start("hold")
                plan = request(info, "/api/v1/tasks/patterns/plan", dict(snapshotId=info["snapshot"],
                    requirementIds=["REQ-FIFO-001"], externalAllowed=False))
                accepted = request(info, "/api/v1/tasks/patterns/execute",
                                   dict(taskId=plan["taskId"], snapshotId=info["snapshot"]))
                job_id = accepted["jobId"]
                partial = wait_job(info, job_id, lambda j: j["completedUnits"] >= 1)
                self.assertGreater(partial["totalUnits"], 1)
                self.assertLess(partial["completedUnits"], partial["totalUnits"])
                stop()
                restarted, resumed_log = start("resume")
                self.assertEqual(info["snapshot"], restarted["snapshot"])
                restored = wait_job(restarted, job_id, lambda j: j["state"] == "canceled")
                self.assertEqual(restored["completedUnits"], partial["completedUnits"])
                request(restarted, f"/api/v1/tasks/patterns/jobs/{job_id}/resume",
                        dict(snapshotId=restarted["snapshot"]))
                done = wait_job(restarted, job_id, lambda j: j["state"] in {"completed", "failed", "stale"})
                self.assertEqual(done["state"], "completed", done)
                self.assertEqual(done["completedUnits"], done["totalUnits"])
                first_ids = first_log.read_text(encoding="utf8").splitlines()
                resumed_ids = resumed_log.read_text(encoding="utf8").splitlines()
                finished_ids = [item for item in first_ids if not item.startswith("OB-SYN-")]
                self.assertEqual(len(finished_ids), partial["completedUnits"])
                self.assertTrue(set(finished_ids).isdisjoint(resumed_ids))
                self.assertEqual(len(resumed_ids), len(set(resumed_ids)))
                self.assertEqual(len(resumed_ids), done["totalUnits"] - partial["completedUnits"])
                result = request(restarted, f"/api/v1/tasks/patterns/jobs/{job_id}?snapshot={restarted['snapshot']}")
                self.assertEqual(result["data"]["duplicateCandidateCount"], 0)
                proposals = result["data"]["proposals"]
                candidate_ids = [item["id"] for item in proposals]
                obligation_refs = [ref for item in proposals for check in item["expected"]
                                   for ref in check["obligationRefs"]]
                self.assertEqual(len(candidate_ids), len(set(candidate_ids)))
                self.assertEqual(len(obligation_refs), len(set(obligation_refs)))
                self.assertEqual(len(proposals), min(100, done["totalUnits"]))
            finally:
                stop()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        child(*sys.argv[2:])
    else:
        unittest.main()
