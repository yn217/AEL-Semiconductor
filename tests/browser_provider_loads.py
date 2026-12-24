"""Verify the RTL plan shows provider distribution before execution."""
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from browser_rtl_result_pages import ModuleHandler
from playwright.sync_api import expect, sync_playwright


def main():
    viewer = Path(__file__).resolve().parents[1] / "viewer"
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(ModuleHandler, directory=str(viewer))) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            page.route("**/test-page", lambda route: route.fulfill(content_type="text/html",
                body='<button id="ai-open">Open</button>'))
            loads = [dict(providerId=provider, modelId=provider, isLocal=False, assignmentCount=1,
                          rangeCount=1, sourceBytes=size, contextBytes=size+10)
                     for provider, size in [("ASTRA", 600000), ("MODEL-B", 100000)]]
            def api(route):
                if route.request.method == "POST":
                    route.fulfill(json={"data": {"jobId": "JOB-PLAN"}})
                else:
                    route.fulfill(json={"data": {"state": "completed", "result": {
                        "taskId": "TASK", "snapshotId": "snap", "status": "queued", "coveredBytes": 700000,
                        "sourceBytes": 700000, "contextBytes": 700010, "strategy": "module",
                        "complete": True, "assignmentCount": 0, "assignments": [], "providerLoads": loads,
                        "diagnostics": [], "unprocessedRangeCount": 0}}})
            page.route("**/api/v1/tasks/rtl/plan-jobs**", api)
            page.goto(f"http://127.0.0.1:{server.server_port}/test-page")
            page.evaluate("""async () => {
              const {setupTaskRunner}=await import('/features/change-review/task.js')
              setupTaskRunner({projectId:'P',profileId:'default',snapshotId:'snap',session:'test',
                records:[{id:'RTL',kind:'Artifact',artifactKind:'rtl',path:'a.sv'}]},
                ()=>({id:'REQ',kind:'Requirement'}),()=>{})
            }""")
            page.locator("#ai-open").click()
            page.locator("[data-plan]").click()
            table = page.locator("[data-assignments] table")
            expect(table).to_contain_text("ASTRA / ASTRA")
            expect(table).to_contain_text("MODEL-B / MODEL-B")
            expect(table.locator("tr")).to_have_count(3)
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()
