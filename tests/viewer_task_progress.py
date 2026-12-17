"""Browser check that validated RTL candidates surface before a long task finishes."""
import json
from hashlib import sha256
from pathlib import Path
import shutil
import sys
import tempfile
from threading import Event, Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import serve
from task_router import ProviderSpec


class DelayedAstraAdapter:
    provider_id = "ASTRA"
    model_id = "Astra-Progress-Fixture"
    is_local = False

    def __init__(self, model):
        self.model = model
        self.release = Event()
        self.later_batch_started = Event()

    def generate(self, task, assignment):
        requirement = json.loads(task.preamble)["requirements"][0]
        artifact_id = assignment.contexts[0][0].artifact_id
        module = next((ref for ref, payload in assignment.contexts if b"module sync_fifo" in payload), None)
        if module:
            index = self.model.sv_index(artifact_id)
            node = next(item for item in index.nodes
                        if item["locator"]["nodeKind"] == "ModuleDeclaration"
                        and module.start_byte <= item["startByte"] and item["endByte"] <= module.end_byte)
            proposals = [{"requirementId": requirement["requirementId"],
                "acceptanceId": requirement["acceptance"][0]["id"],
                "relation": "implemented_by", "targetArtifactId": artifact_id,
                "rangeId": module.range_id, "span": node["span"], "role": "module",
                "rationale": "Candidate from the first complete module range.",
                "limitations": ["Review signal-level behavior."], "confidence": "candidate"}]
        else:
            proposals = []
            if any(ref.start_byte > 300_000 for ref, _ in assignment.contexts):
                self.later_batch_started.set()
                if not self.release.wait(timeout=20):
                    raise TimeoutError("test did not release delayed Astra batch")
        return {"taskId": task.task_id, "snapshotId": task.snapshot_id,
            "profileId": task.profile_id, "templateVersion": "astra-progress-fixture-v1",
            "generatedAt": "2026-12-16T10:00:00Z", "unresolved": [],
            "searchedArtifactIds": [artifact_id], "proposals": proposals}


class TestHTTPServer(serve.ThreadingHTTPServer):
    def __exit__(self, *args):
        self.shutdown()
        thread = getattr(self, "test_thread", None)
        if thread:
            thread.join(timeout=2)
        return super().__exit__(*args)


with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    project = shutil.copytree(serve.PROJECT, Path(folder) / "fixture",
                              ignore=shutil.ignore_patterns(".sael-cache"))
    rtl = project / "rtl/sync_fifo.sv"
    with rtl.open("ab") as stream:
        stream.write(b"// padding for multiple bounded provider assignments\n" * 13_000)
    artifact_path = project / ".sael/artifacts/ART-RTL.json"
    artifact = json.loads(artifact_path.read_text("utf8"))
    artifact["contentHash"] = sha256(rtl.read_bytes()).hexdigest()
    artifact_path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    provider = ProviderSpec("ASTRA", "Astra-Progress-Fixture", frozenset({"propose_rtl_links"}),
                            300_000, frozenset({"internal"}), is_local=False)
    with TestHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project, server.profile = project, None
        server.task_providers = (provider,)
        server.task_adapters = {}
        server.external_send_enabled = True
        server.state = serve.State(server)
        model = server.state.refresh()
        adapter = DelayedAstraAdapter(model)
        server.state.task_adapters["ASTRA"] = adapter
        thread = Thread(target=server.serve_forever, daemon=True)
        server.test_thread = thread
        thread.start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        execute_assignment = serve.task_router.execute_assignment

        def trace_assignment(*args, **kwargs):
            try:
                return execute_assignment(*args, **kwargs)
            except Exception as error:
                print("assignment-validation-debug", type(error).__name__, str(error))
                raise

        try:
            serve.task_router.execute_assignment = trace_assignment
            page = browser.new_page()
            page.set_default_timeout(12000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            page.locator("#spec .raw").first.wait_for()
            page.locator("#ai-open").click()
            page.locator("#task-dialog [data-external]").check()
            page.locator("#task-dialog [data-plan]").click()
            page.locator("#task-dialog [data-run]").wait_for(state="visible")
            expect(page.locator("#task-dialog [data-assignments]")).to_contain_text("ASTRA")
            page.locator("#task-dialog [data-run]").click()
            candidate = page.locator("#task-dialog [data-candidates] article button").first
            try:
                expect(page.locator("#task-dialog [data-candidates]")).to_contain_text("途中候補", timeout=5000)
            except AssertionError:
                job = next(iter(server.state.task_jobs.values()))
                print("partial-job-debug", job["state"], job["completedUnits"],
                      job["diagnostics"], job["data"])
                raise
            expect(candidate).to_be_visible()
            expect(candidate).to_be_disabled()
            assert adapter.later_batch_started.wait(timeout=3), "later Astra assignment did not start"
            adapter.release.set()
            expect(candidate).to_be_enabled(timeout=12000)
            candidate.click()
            expect(page.locator("#review-preview")).to_contain_text("Candidate from the first complete module range.")
            assert not errors, errors
        finally:
            serve.task_router.execute_assignment = execute_assignment
            adapter.release.set()
            browser.close()
            server.shutdown()
            thread.join(timeout=2)
