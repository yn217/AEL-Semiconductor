"""Focused browser E2E for change impact evidence jumping into the split viewer."""
import shutil
import sys
import tempfile
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve
from task_router import ProviderSpec


class LocalImpactAdapter:
    provider_id = "LOCAL-IMPACT"
    model_id = "Local-Impact-Browser-Fixture"
    is_local = True

    def generate(self, task, assignment):
        import json
        identity = json.loads(task.preamble.decode("utf8"))
        ref, payload = assignment.contexts[0]
        lines = payload.decode("utf8").splitlines()
        index = next(i for i, line in enumerate(lines) if "wr_accept" in line)
        quote = lines[index]
        trace_id = identity["impactedTraces"][0]["id"]
        requirement_id = next(item["id"] for item in reversed(identity["requirements"])
                              if item["id"] != "REQ-FIFO-003-A")
        return {"taskId": task.task_id, "snapshotId": task.snapshot_id,
            "profileId": task.profile_id, "templateVersion": "local-browser-impact-v1",
            "generatedAt": "2026-12-16T10:00:00Z",
            "summary": "Recheck the linked FIFO admission behavior.", "unresolved": [],
            "findings": [{"artifactId": ref.artifact_id, "rangeId": ref.range_id,
                "span": {"startLine": ref.start_line + index, "startColumn": 1,
                    "endLine": ref.start_line + index, "endColumn": len(quote) + 1},
                "quote": quote, "relatedIds": [trace_id, requirement_id], "risk": "medium",
                "concern": "The admission guard changed and needs comparison with the requirement.",
                "recommendedChecks": ["Review the full and empty boundary cases."]}]}


def main():
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as playwright:
        project = shutil.copytree(serve.PROJECT, Path(temp) / "fixture",
            ignore=shutil.ignore_patterns(".sael-cache"))
        baseline = model_loader.load(project)
        rtl = project / "rtl" / "sync_fifo.sv"
        rtl.write_text(rtl.read_text(encoding="utf8") + "\n// impact E2E source revision\n", encoding="utf8")
        current = model_loader.load(project, full=True)
        adapter = LocalImpactAdapter()
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project, server.profile = project, None
            server.task_providers = (ProviderSpec(adapter.provider_id, adapter.model_id,
                frozenset({"review_change_impact"}), 600_000,
                frozenset({"internal"}), is_local=True),)
            server.task_adapters = {adapter.provider_id: adapter}
            server.state = serve.State(server)
            eager_limit = serve.EAGER_LIMIT
            serve.EAGER_LIMIT = 10  # exercise the catalog + on-demand requirement hydration path
            try:
                server.state.publish(current)
            finally:
                serve.EAGER_LIMIT = eager_limit
            server.state.versions = (current, baseline)
            assert current.browse is not None
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator("#spec .raw").first.wait_for()
                page.locator("details:has(#ai-open) > summary").click()
                page.locator("#ai-open").click()
                page.locator("#task-dialog [data-kind]").select_option("review_change_impact")
                page.locator("#task-dialog [data-plan]").click()
                expect(page.locator("#task-dialog [data-assignments]")).to_contain_text("LOCAL-IMPACT")
                page.locator("#task-dialog [data-run]").click()
                finding = page.locator("#task-dialog [data-candidates] article article").first
                expect(finding).to_contain_text("wr_accept", timeout=20000)
                finding.get_by_role("button", name="根拠を左右比較で開く").click()
                expect(page.locator("#task-dialog")).to_be_hidden()
                expect(page.locator("#spec .raw").first).to_be_visible()
                expect(page.locator("#rtl")).to_contain_text("assign wr_accept = rst_n && wr_en && !full;")
                assert page.locator("#rtl").evaluate("pane => pane.scrollTop") > 0
                # Isolate rendering of versioned checkpoint evidence from the API
                # comparison, which has its own deterministic unit tests.
                import json
                payload = dict(start=0, next=None, total=1, baselineSnapshotId=baseline.snapshot_id,
                    snapshotId=current.snapshot_id, items=[dict(id="VP-TEST", kind="VerificationPattern",
                    change="review_candidate", present=True, checkpointReview=dict(total=1, items=[
                        dict(id="CP-TEST", scope="linked", requirementIds=["REQ-FIFO-003-A"],
                             evidenceCount=1, evidenceRunIds=["RUN-TEST"], evidenceVersions={
                                 "before": dict(count=1, items=[dict(runId="RUN-TEST", runState="current",
                                     recordedStatus="pass", provenance="real")]),
                                 "after": dict(count=1, items=[dict(runId="RUN-TEST", runState="stale",
                                     recordedStatus="pass", provenance="real")])})]))])
                page.route("**/api/v1/change-impact?*", lambda route: route.fulfill(
                    status=200, content_type="application/json", body=json.dumps(payload)))
                page.locator("details:has(#diff-open) > summary").click()
                page.locator("#diff-open").click()
                page.locator("[data-impact]").click()
                page.get_by_text("比較画面で確認").click()
                expect(page.get_by_text("比較先", exact=False).last).to_contain_text("旧入力版")
                page.unroute("**/api/v1/change-impact?*")
                assert not errors, errors
            finally:
                browser.close()
                server.shutdown()
                thread.join(timeout=2)


if __name__ == "__main__":
    main()
