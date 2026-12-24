"""Isolated local fixture for inspecting partial pattern retry in the Workbench."""
import argparse
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from task_router import ProviderSpec, TaskRouter, prepare_pattern_task


class RetryHandler(serve.Handler):
    def respond(self):
        if urlsplit(self.path).path == '/app/bootstrap.js':
            model = self.state.versions[0]
            key = f'sael:last-pattern-job:{model.config["projectId"]}:{model.profile}'
            value = json.dumps(dict(jobId='JOB-RETRY-PROBE', snapshotId=model.snapshot_id))
            seed = f'localStorage.setItem({json.dumps(key)}, {json.dumps(value)});\n'.encode()
            return self.send(seed + (ROOT / 'viewer/app/bootstrap.js').read_bytes(), mime='text/javascript')
        return super().respond()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=18765)
    args = parser.parse_args()
    provider = ProviderSpec('LOCAL-PROBE', 'Synthetic', frozenset({'propose_pattern'}),
                            5_000_000, frozenset({'internal'}), is_local=True)
    adapter = SimpleNamespace(provider_id=provider.provider_id, model_id=provider.model_id, is_local=True)
    with TemporaryDirectory() as temporary, ThreadingHTTPServer(('127.0.0.1', args.port), RetryHandler) as server:
        server.project = Path(shutil.copytree(ROOT / 'examples/sync_fifo', Path(temporary) / 'fixture',
            ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench', '__pycache__')))
        server.task_cache = Path(temporary) / 'jobs.sqlite'
        server.task_providers, server.task_adapters = (provider,), {provider.provider_id: adapter}
        server.external_send_enabled = False
        server.state = serve.State(server)
        server.state.refresh()
        model = server.state.versions[0]
        task, context = prepare_pattern_task(model, 'TASK-RETRY-PROBE', ['REQ-FIFO-002'])
        plan = TaskRouter().plan(task, [provider])
        assert plan.assignments
        state = server.state._new_pattern_state(model, task, plan, context)
        state['finished'] = set(range(1, len(plan.assignments)))
        state['failed'] = {0}
        job = dict(jobId='JOB-RETRY-PROBE', taskId=task.task_id, snapshotId=model.snapshot_id,
                   profileId=model.profile, state='completed', completedUnits=len(state['finished']),
                   totalUnits=len(plan.assignments), message='Synthetic failed assignment',
                   data=dict(status='incomplete_search', proposals=[], unresolved=[]), diagnostics=[], _pat=state)
        server.state.task_jobs[job['jobId']] = job
        with server.state.task_lock:
            server.state._persist_pattern_job_locked(job)
        # The probe exercises scheduling and UI only. It never generates or approves candidates.
        with patch.object(serve.task_router, 'execute_pattern_assignment',
                          return_value=dict(proposals=[], unresolved=[], searchedArtifactIds=[])):
            print(f'PROBE_URL http://127.0.0.1:{server.server_port}/', flush=True)
            server.serve_forever()


if __name__ == '__main__':
    main()
