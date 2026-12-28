"""#66 / PRD-015, AT-020: external sending of RTL/spec is off by default, needs two explicit keys, and nothing leaves the
machine in the default path. Real CLI parser, real HTTP, real fixture; a socket guard records any non-loopback connect."""
import json
import os
import socket
import sys
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import serve
import security_confidentiality
from provider_test_policy import send_policy, work_policy
from providers import ResponsesAdapter
from task_router import ProviderSpec

REMOTE = ProviderSpec("REMOTE-MODEL", "Remote", frozenset({"propose_rtl_links", "extract_requirement", "propose_pattern", "propose_checkpoint_links", "review_conflict"}), 2 * 1024 * 1024, frozenset({"internal"}), is_local=False)


class Spy:
    """A remote adapter that records any attempt to hand it source text."""
    provider_id, model_id, is_local = "REMOTE-MODEL", "Remote", False

    def __init__(self):
        self.calls = 0

    def generate(self, task, assignment):
        self.calls += 1
        raise AssertionError("source text must not reach a remote provider")


def loopback(host):
    return str(host) in ("127.0.0.1", "::1", "localhost", "0.0.0.0", "") or str(host).startswith("127.")


class ExternalSend(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = model_loader.load(ROOT / "examples" / "sync_fifo")

    def serve_with(self, **flags):
        self.spy = Spy()
        project = getattr(self, "project_dir", ROOT / "examples" / "sync_fifo")
        providers = getattr(self, "providers", (REMOTE,))
        adapters = getattr(self, "adapters", {"REMOTE-MODEL": self.spy})
        server = SimpleNamespace(project=project, profile=None, server_port=8765,
                                 task_providers=providers, task_adapters=adapters,
                                 ai_work_policy=flags.pop("ai_work_policy", None), **flags)
        self.state = serve.State(server)
        self.model = self.state.publish(getattr(self, "project_model", self.base))
        outer = self

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.project, self.httpd.state = self.state.project, self.state
        thread = Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        self.attempts = []
        real = socket.socket.connect

        def guarded(sock, address, *a, **k):
            if isinstance(address, tuple) and not loopback(address[0]):
                outer.attempts.append(address)
                raise OSError("blocked by the test: non-loopback connect")
            return real(sock, address, *a, **k)
        socket.socket.connect = guarded
        self.addCleanup(setattr, socket.socket, "connect", real)

    def plan(self, **body):
        data = json.dumps(dict(snapshotId=self.model.snapshot_id, artifactId="ART-RTL", requirementIds=["REQ-FIFO-003-A"], **body)).encode()
        request = Request(self.url + "/api/v1/tasks/rtl/plan", data=data, method="POST", headers={
            "Content-Type": "application/json", "Origin": self.url, "X-SAEL-Session": self.state.token, "X-SAEL-Confirm": "yes"})
        with urlopen(request, timeout=20) as response:
            return json.loads(response.read())["data"]

    def test_the_serve_command_defaults_to_no_external_send(self):
        import sael
        captured = []
        real = serve.run
        serve.run = lambda *args, **kwargs: captured.append(kwargs)
        try:
            sael.main(["--project", str(ROOT / "examples" / "sync_fifo"), "serve", "--no-open"])
            sael.main(["--project", str(ROOT / "examples" / "sync_fifo"), "serve", "--no-open", "--allow-external-send"])
        finally:
            serve.run = real
        self.assertEqual([kw["external_send_enabled"] for kw in captured], [False, True])   # only the explicit flag turns it on

    def test_non_boolean_server_setting_does_not_enable_external_send(self):
        self.serve_with(external_send_enabled='false')
        self.assertFalse(self.state.external_send_enabled)
        plan = self.plan(externalAllowed=True)
        self.assertEqual((plan['status'], self.spy.calls, self.attempts), ('needs_input', 0, []))

    def test_default_server_refuses_a_remote_provider_even_when_the_task_allows_it(self):
        self.serve_with()                                                                  # external_send_enabled not set
        self.assertFalse(self.state.external_send_enabled)
        plan = self.plan(externalAllowed=True)
        self.assertEqual((plan["status"], plan["assignments"]), ("needs_input", []))
        self.assertFalse(plan["externalSendEnabled"])
        self.assertEqual((self.spy.calls, self.attempts), (0, []))
        self.assertNotIn("module sync_fifo", json.dumps(plan))                             # no source text in the plan either

    def test_enabling_the_server_flag_alone_is_not_enough_the_task_must_allow_it_too(self):
        self.serve_with(external_send_enabled=True)
        plan = self.plan()                                                                 # externalAllowed defaults to False
        self.assertEqual((plan["status"], plan["assignments"]), ("needs_input", []))
        self.assertTrue(plan["externalSendEnabled"])
        self.assertEqual(self.spy.calls, 0)

    def test_only_both_explicit_keys_route_to_the_remote_provider_and_planning_still_sends_nothing(self):
        self.serve_with(external_send_enabled=True)
        plan = self.plan(externalAllowed=True)
        self.assertEqual(plan["status"], "queued")
        self.assertEqual(plan["assignments"][0]["providerId"], "REMOTE-MODEL")
        self.assertTrue(plan["externalSendEnabled"])
        self.assertEqual((self.spy.calls, self.attempts), (0, []))                         # a plan is not a send

    def post(self, path, **body):
        request = Request(self.url + path, data=json.dumps(body).encode(), method="POST", headers={
            "Content-Type": "application/json", "Origin": self.url, "X-SAEL-Session": self.state.token, "X-SAEL-Confirm": "yes"})
        try:
            with urlopen(request, timeout=20) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read() or b"{}")

    def test_execute_is_refused_when_the_server_key_is_gone_after_planning_and_nothing_is_sent(self):
        self.serve_with(external_send_enabled=True)
        plan = self.plan(externalAllowed=True)
        self.assertEqual(plan["status"], "queued")                                         # planned while both keys were set
        jobs_before = set(self.state.task_jobs)
        self.state.external_send_enabled = False                                           # the key is revoked before execution
        status, body = self.post("/api/v1/tasks/rtl/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
        self.assertEqual(status, 403, body)
        self.assertEqual((self.spy.calls, self.attempts), (0, []))
        self.assertEqual(set(self.state.task_jobs), jobs_before)                           # no job was created
        self.assertIn(plan["taskId"], self.state.task_plans)                               # and the plan is still waiting
        self.state.external_send_enabled = True                                            # with the key back it is accepted
        status, body = self.post("/api/v1/tasks/rtl/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
        self.assertEqual(status, 202, body)
        for _ in range(100):                                                               # let the worker finish before cleanup
            with self.state.task_lock:
                if all(job["state"] not in ("queued", "running") for job in self.state.task_jobs.values()):
                    break
            time.sleep(0.05)

    def test_requirement_execute_is_refused_when_either_key_is_gone_and_nothing_is_sent(self):
        self.serve_with(external_send_enabled=True)
        _, body = self.post("/api/v1/tasks/requirements/plan", snapshotId=self.model.snapshot_id,
                            artifactId="ART-SPEC", externalAllowed=True)
        plan = body["data"]
        self.assertEqual((plan["status"], plan["assignments"][0]["providerId"]), ("queued", "REMOTE-MODEL"))
        jobs_before = set(self.state.task_jobs)
        self.state.external_send_enabled = False                                           # server key revoked
        status, body = self.post("/api/v1/tasks/requirements/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
        self.assertEqual(status, 403, body)
        self.assertEqual((self.spy.calls, self.attempts, set(self.state.task_jobs)), (0, [], jobs_before))
        self.assertIn(plan["taskId"], self.state.task_plans)
        self.state.external_send_enabled = True
        status, body = self.post("/api/v1/tasks/requirements/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
        self.assertEqual(status, 202, body)
        for _ in range(100):
            with self.state.task_lock:
                if all(job["state"] not in ("queued", "running") for job in self.state.task_jobs.values()):
                    break
            time.sleep(0.05)

    def test_requirement_execute_is_refused_when_the_task_key_is_gone_after_planning(self):
        import dataclasses
        self.serve_with(external_send_enabled=True)
        _, body = self.post("/api/v1/tasks/requirements/plan", snapshotId=self.model.snapshot_id,
                            artifactId="ART-SPEC", externalAllowed=True)
        plan = body["data"]
        self.assertEqual(plan["status"], "queued")
        with self.state.task_lock:                                                         # the stored plan loses its task key
            model, task, stored, context = self.state.task_plans[plan["taskId"]]
            self.state.task_plans[plan["taskId"]] = (model, dataclasses.replace(task, external_allowed=False), stored, context)
        jobs_before = set(self.state.task_jobs)
        status, body = self.post("/api/v1/tasks/requirements/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
        self.assertEqual(status, 403, body)
        self.assertEqual((self.spy.calls, self.attempts, set(self.state.task_jobs)), (0, [], jobs_before))

    def test_requirement_plan_without_the_task_key_has_nothing_to_execute(self):
        self.serve_with(external_send_enabled=True)
        _, body = self.post("/api/v1/tasks/requirements/plan", snapshotId=self.model.snapshot_id, artifactId="ART-SPEC")
        plan = body["data"]
        self.assertEqual((plan["status"], plan["assignments"]), ("needs_input", []))
        jobs_before = set(self.state.task_jobs)
        status, _ = self.post("/api/v1/tasks/requirements/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
        self.assertGreaterEqual(status, 400)
        self.assertEqual((self.spy.calls, self.attempts, set(self.state.task_jobs)), (0, [], jobs_before))

    def test_pattern_execute_is_refused_when_the_server_key_or_the_task_key_is_gone(self):
        import dataclasses
        for revoke in ("server", "task"):
            with self.subTest(revoke=revoke):
                self.serve_with(external_send_enabled=True)
                _, body = self.post("/api/v1/tasks/patterns/plan", snapshotId=self.model.snapshot_id,
                                    requirementIds=["REQ-FIFO-001"], externalAllowed=True)
                plan = body["data"]
                self.assertEqual((plan["status"], plan["assignments"][0]["providerId"]), ("queued", "REMOTE-MODEL"))
                if revoke == "server":
                    self.state.external_send_enabled = False
                else:
                    with self.state.task_lock:
                        model, task, stored, context = self.state.task_plans[plan["taskId"]]
                        self.state.task_plans[plan["taskId"]] = (model, dataclasses.replace(task, external_allowed=False), stored, context)
                jobs_before = set(self.state.task_jobs)
                status, body = self.post("/api/v1/tasks/patterns/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
                self.assertEqual(status, 403, body)
                self.assertEqual((self.spy.calls, self.attempts, set(self.state.task_jobs)), (0, [], jobs_before))

    def test_checkpoint_and_review_execute_are_refused_when_the_server_key_or_the_task_key_is_gone(self):
        import dataclasses
        cases = (("checkpoints", {"patternId": "VP-FIFO-001-01", "artifactId": "ART-SVA"}),
                 ("reviews", {"traceId": "TR-RTL-001"}))
        for kind, extra in cases:
            for revoke in ("server", "task"):
                with self.subTest(kind=kind, revoke=revoke):
                    self.serve_with(external_send_enabled=True)
                    _, body = self.post(f"/api/v1/tasks/{kind}/plan", snapshotId=self.model.snapshot_id,
                                        externalAllowed=True, **extra)
                    plan = body["data"]
                    self.assertEqual((plan["status"], plan["assignments"][0]["providerId"]), ("queued", "REMOTE-MODEL"))
                    if revoke == "server":
                        self.state.external_send_enabled = False
                    else:
                        with self.state.task_lock:
                            entry = self.state.task_plans[plan["taskId"]]
                            self.state.task_plans[plan["taskId"]] = (entry[0], dataclasses.replace(entry[1], external_allowed=False)) + tuple(entry[2:])
                    jobs_before = set(self.state.task_jobs)
                    status, body = self.post(f"/api/v1/tasks/{kind}/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
                    self.assertEqual(status, 403, body)
                    self.assertEqual((self.spy.calls, self.attempts, set(self.state.task_jobs)), (0, [], jobs_before))

    def test_resume_provider_check_refuses_remote_assignments_when_either_key_is_gone(self):
        import dataclasses
        self.serve_with(external_send_enabled=True)
        plan = self.plan(externalAllowed=True)
        _model, task, stored = self.state.task_plans[plan["taskId"]][:3]
        self.assertTrue(any(not a.is_local for a in stored.assignments))
        self.state._check_resume_providers(stored.assignments, task)                       # both keys: allowed
        with self.assertRaises(PermissionError):
            self.state._check_resume_providers(stored.assignments, dataclasses.replace(task, external_allowed=False))
        self.state.external_send_enabled = False
        with self.assertRaises(PermissionError):
            self.state._check_resume_providers(stored.assignments, task)
        self.assertEqual((self.spy.calls, self.attempts), (0, []))

    def wait_idle(self):
        for _ in range(200):
            with self.state.task_lock:
                if all(job["state"] not in ("queued", "running") for job in self.state.task_jobs.values()):
                    return
            time.sleep(0.05)
        self.fail("jobs did not finish")

    def new_project(self):
        import sael
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "IP"
        self.assertEqual(sael.execute(sael.parse(["init", "--root", str(root)]))[1], 0)
        self.project_dir, self.project_model = root, model_loader.load(root)
        return root

    def plan_new_project(self, **body):
        return self.post("/api/v1/tasks/rtl/plan", snapshotId=self.model.snapshot_id, artifactId="ART-RTL",
                         requirementIds=["REQ-GATE-001"], **body)

    def test_a_new_project_defaults_to_no_external_send_and_needs_both_keys(self):
        import sael
        root = self.new_project()
        captured, real = [], serve.run
        serve.run = lambda *args, **kwargs: captured.append(kwargs)
        try:
            sael.main(["--project", str(root), "serve", "--no-open"])
        finally:
            serve.run = real
        self.assertEqual([kw["external_send_enabled"] for kw in captured], [False])
        for flags, task_allows in (({}, True), ({"external_send_enabled": True}, False)):
            with self.subTest(flags=flags, task_allows=task_allows):
                self.serve_with(**flags)
                self.assertEqual(self.state.external_send_enabled, bool(flags))
                status, body = self.plan_new_project(externalAllowed=task_allows)
                self.assertEqual(status, 200, body)
                plan = body["data"]
                self.assertEqual((plan["status"], plan["assignments"]), ("needs_input", []))
                self.assertEqual((self.spy.calls, self.attempts), (0, []))
                self.assertNotIn("sael_gate", json.dumps(plan).replace("sael_gate.sv", ""))
        self.serve_with(external_send_enabled=True)
        status, body = self.plan_new_project(externalAllowed=True)
        self.assertEqual((body["data"]["status"], body["data"]["assignments"][0]["providerId"]), ("queued", "REMOTE-MODEL"))
        self.assertEqual((self.spy.calls, self.attempts), (0, []))

    def test_execute_sends_to_the_remote_adapter_only_when_both_keys_are_set(self):
        self.serve_with(external_send_enabled=True, ai_work_policy=work_policy())
        _, body = self.post("/api/v1/tasks/rtl/plan", snapshotId=self.model.snapshot_id, artifactId="ART-RTL",
                            requirementIds=["REQ-FIFO-003-A"], externalAllowed=True)
        plan = body["data"]
        self.assertEqual(self.spy.calls, 0)
        status, body = self.post("/api/v1/tasks/rtl/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
        self.assertEqual(status, 202, body)
        self.wait_idle()
        self.assertGreaterEqual(self.spy.calls, 1)                                         # the explicit path really reaches the adapter

    def test_both_keys_without_an_approved_ai_work_policy_still_send_nothing(self):
        self.serve_with(external_send_enabled=True)
        _, body = self.post("/api/v1/tasks/rtl/plan", snapshotId=self.model.snapshot_id, artifactId="ART-RTL",
                            requirementIds=["REQ-FIFO-003-A"], externalAllowed=True)
        plan = body["data"]
        self.assertEqual(plan["status"], "queued")
        status, body = self.post("/api/v1/tasks/rtl/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
        self.assertEqual(status, 202, body)
        self.wait_idle()
        self.assertEqual((self.spy.calls, self.attempts), (0, []))
        job = next(job for job in self.state.task_jobs.values() if job["taskId"] == plan["taskId"])
        self.assertEqual(job["data"]["status"], "incomplete_search")

    def test_provider_config_declares_a_remote_route_that_still_needs_both_keys(self):
        import providers
        from unittest.mock import patch
        from urllib.error import URLError
        with TemporaryDirectory() as tmp:
            config = Path(tmp) / "providers.json"
            config.write_text(json.dumps({"providers": [{"providerId": "CFG-REMOTE", "modelId": "m", "baseUrl": "https://example.invalid/v1",
                                                         "apiKeyEnv": "SAEL_TEST_PRD015_KEY"}]}), encoding="utf8")
            with patch.dict("os.environ"):
                os.environ.pop("SAEL_TEST_PRD015_KEY", None)
                specs, adapters = providers.load_provider_config(config)
                self.assertEqual((len(specs), adapters), (1, {}))                          # no credential: route visible, no adapter
            patcher = patch.dict("os.environ", {"SAEL_TEST_PRD015_KEY": "test-key"})       # the key is read again at send time
            patcher.start()
            self.addCleanup(patcher.stop)
            specs, adapters = providers.load_provider_config(config)
        self.assertFalse(specs[0].is_local)
        self.assertFalse(adapters["CFG-REMOTE"].is_local)
        requests = []

        def fake_open(request, timeout):
            requests.append(request)
            raise URLError("blocked by the test")
        self.providers, self.adapters = specs, adapters
        with patch.object(providers, "_open_provider", fake_open):
            self.serve_with(ai_work_policy=work_policy())                                  # server flag off
            _, body = self.post("/api/v1/tasks/rtl/plan", snapshotId=self.model.snapshot_id, artifactId="ART-RTL",
                                requirementIds=["REQ-FIFO-003-A"], externalAllowed=True)
            self.assertEqual((body["data"]["status"], body["data"]["assignments"]), ("needs_input", []))
            self.serve_with(external_send_enabled=True, ai_work_policy=work_policy(),
                            send_policy=send_policy("CFG-REMOTE", ("ART-RTL", "ART-SPEC")))  # task key off
            _, body = self.post("/api/v1/tasks/rtl/plan", snapshotId=self.model.snapshot_id, artifactId="ART-RTL",
                                requirementIds=["REQ-FIFO-003-A"])
            self.assertEqual((body["data"]["status"], body["data"]["assignments"]), ("needs_input", []))
            self.assertEqual(requests, [])
            _, body = self.post("/api/v1/tasks/rtl/plan", snapshotId=self.model.snapshot_id, artifactId="ART-RTL",
                                requirementIds=["REQ-FIFO-003-A"], externalAllowed=True)
            plan = body["data"]
            self.assertEqual((plan["status"], plan["assignments"][0]["providerId"]), ("queued", "CFG-REMOTE"))
            self.assertEqual(requests, [])                                                 # planning sends nothing
            self.state.external_send_enabled = False
            status, _ = self.post("/api/v1/tasks/rtl/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
            self.assertEqual(status, 403)
            self.assertEqual(requests, [])
            self.state.external_send_enabled = True
            status, body = self.post("/api/v1/tasks/rtl/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
            self.assertEqual(status, 202, body)
            self.wait_idle()
        self.assertGreaterEqual(len(requests), 1)
        self.assertEqual(requests[0].full_url, "https://example.invalid/v1/responses")

    def test_rtl_execute_is_refused_when_the_task_key_is_gone_after_planning(self):
        import dataclasses
        self.serve_with(external_send_enabled=True)
        plan = self.plan(externalAllowed=True)
        self.assertEqual(plan["status"], "queued")
        with self.state.task_lock:
            entry = self.state.task_plans[plan["taskId"]]
            self.state.task_plans[plan["taskId"]] = (entry[0], dataclasses.replace(entry[1], external_allowed=False)) + tuple(entry[2:])
        jobs_before = set(self.state.task_jobs)
        status, body = self.post("/api/v1/tasks/rtl/execute", taskId=plan["taskId"], snapshotId=plan["snapshotId"])
        self.assertEqual(status, 403, body)
        self.assertEqual((self.spy.calls, self.attempts, set(self.state.task_jobs)), (0, [], jobs_before))

    def test_resume_over_http_is_refused_when_either_key_is_gone_and_allowed_with_both(self):
        import dataclasses
        self.serve_with(external_send_enabled=True, ai_work_policy=work_policy())
        plan = self.plan(externalAllowed=True)
        model, task, stored = self.state.task_plans[plan["taskId"]][:3]
        job_id = "JOB-RESUME"

        def make_job(task_value):
            with self.state.task_lock:
                self.state.task_jobs[job_id] = dict(jobId=job_id, taskId=task.task_id, snapshotId=plan["snapshotId"],
                    profileId=plan["profileId"], state="canceled", completedUnits=0, totalUnits=len(stored.assignments),
                    message="c", data=None, diagnostics=[], _task=task_value, _plan=stored, _model=model,
                    _finishedAssignments=set(), _cancelRequested=True)

        def resume():
            return self.post(f"/api/v1/tasks/rtl/jobs/{job_id}/resume", snapshotId=plan["snapshotId"])
        make_job(dataclasses.replace(task, external_allowed=False))                        # task key gone
        status, body = resume()
        self.assertEqual(status, 403, body)
        self.assertEqual(self.state.task_jobs[job_id]["state"], "canceled")
        make_job(task)
        self.state.external_send_enabled = False                                           # server key gone
        status, body = resume()
        self.assertEqual(status, 403, body)
        self.assertEqual((self.state.task_jobs[job_id]["state"], self.spy.calls, self.attempts), ("canceled", 0, []))
        self.state.external_send_enabled = True                                            # both keys: accepted
        status, body = resume()
        self.assertEqual(status, 202, body)
        self.wait_idle()
        self.assertGreaterEqual(self.spy.calls, 1)


class SendPolicyWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = model_loader.load(ROOT / "examples" / "sync_fifo")

    def task_adapter(self, send_policy_value):
        adapter = ResponsesAdapter("REMOTE-MODEL", "Remote", "https://api.openai.com/v1", "SAEL_TEST_UNSET_KEY")
        server = SimpleNamespace(project=ROOT / "examples" / "sync_fifo", profile=None, server_port=8765,
                                 task_providers=(REMOTE,), task_adapters={"REMOTE-MODEL": adapter},
                                 ai_work_policy=None, external_send_enabled=True, send_policy=send_policy_value)
        state = serve.State(server)
        snapshot_id = state.publish(self.base).snapshot_id
        return state._snapshot_task_adapter("REMOTE-MODEL", snapshot_id)._adapter

    def test_configured_send_policy_is_enforced_before_send_for_allowed_artifact(self):
        adapter = self.task_adapter(send_policy("REMOTE-MODEL", ("ART-RTL",)))
        self.assertTrue(adapter.enforce_send_policy)
        self.assertEqual(adapter._guard_send({"ART-RTL"}, "body", {}), {})

    def test_missing_send_policy_denies_every_remote_send(self):
        adapter = self.task_adapter(None)
        self.assertTrue(adapter.enforce_send_policy)
        with self.assertRaises(security_confidentiality.SendDenied) as ctx:
            adapter._guard_send({"ART-RTL"}, "body", {})
        self.assertIn("no-policy", ctx.exception.reasons)


if __name__ == "__main__":
    unittest.main()
