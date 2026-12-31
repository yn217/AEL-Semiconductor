"""Isolated process used by the pattern checkpoint restart integration test."""
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
from threading import Thread
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import serve
from unit import test_pattern_job_resume as fixture


def main():
    directory, phase = Path(sys.argv[1]), sys.argv[2]
    provider_state, model, task, plan, ranges = fixture.make(120)
    options = SimpleNamespace(project=directory, profile=None, server_port=8765,
        task_cache=directory / "jobs.sqlite", task_providers=provider_state.task_providers,
        task_adapters=provider_state.task_adapters)
    state = serve.State(options)
    state.versions = (model,)
    state._attach_task_models(model)
    state.task_plans[task.task_id] = (model, task, plan, ranges)
    calls = []
    obligations = []
    execute = fixture.PatternJobResume().provider(calls)

    def execute_recorded(*args, **kwargs):
        assignment, reader = args[3], args[4]
        context = json.loads(reader(assignment.slices[0]))
        obligations.extend(ob["obligationId"] for req in context["requirements"] for ob in req["obligations"])
        return execute(*args, **kwargs)

    class Handler(serve.Handler):
        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.project, server.state = directory, state
    base = f"http://127.0.0.1:{server.server_port}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def post(path, body):
        request = Request(base + path, data=json.dumps(body).encode(), method="POST", headers={
            "Content-Type": "application/json", "Origin": base, "X-SAEL-Session": state.token,
            "X-SAEL-Confirm": "yes"})
        with urlopen(request, timeout=10) as response:
            return json.load(response)["data"]

    def interrupt(*args, **kwargs):
        result = execute_recorded(*args, **kwargs)
        job_id = next(iter(state.task_jobs))
        post(f"/api/v1/tasks/patterns/jobs/{job_id}/cancel", {"snapshotId": model.snapshot_id})
        return result

    try:
        with patch.object(serve.task_router, "execute_pattern_assignment",
                          side_effect=interrupt if phase == "start" else execute_recorded):
            if phase == "start":
                job_id = post("/api/v1/tasks/patterns/execute", {"taskId": task.task_id,
                                                                "snapshotId": model.snapshot_id})["jobId"]
            else:
                job_id = sys.argv[3]
                post(f"/api/v1/tasks/patterns/jobs/{job_id}/resume", {"snapshotId": model.snapshot_id})
            deadline = time.monotonic() + 15
            while state.task_jobs[job_id]["state"] not in ("canceled", "completed", "failed"):
                if time.monotonic() >= deadline:
                    raise TimeoutError("pattern job did not stop")
                time.sleep(.01)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    job = state.task_job(job_id, model.snapshot_id)
    print(json.dumps(dict(jobId=job_id, state=job["state"], data=job["data"], calls=calls,
                          obligations=obligations)))


if __name__ == "__main__":
    main()
