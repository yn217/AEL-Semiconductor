"""Exercise the RTL result browser with deterministic paged responses."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


class ModuleHandler(SimpleHTTPRequestHandler):
    extensions_map = dict(SimpleHTTPRequestHandler.extensions_map, **{
        ".js": "text/javascript", ".mjs": "text/javascript"})


def main():
    root = Path(__file__).resolve().parents[1]
    handler = partial(ModuleHandler, directory=str(root / "viewer"))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page()
            requests = []
            job_state = "completed"
            page.route("**/test-page", lambda route: route.fulfill(
                content_type="text/html", body='<button id="ai-open">Open</button>'))
            def api(route):
                url = urlsplit(route.request.url)
                params = parse_qs(url.query)
                if url.path.endswith("/results"):
                    requests.append(params)
                    start = int(params["start"][0])
                    kind = params["kind"][0]
                    items = ([{"id": f"C-{i}", "title": f"Candidate {i}"} for i in range(start, min(start+20, 45))]
                             if kind == "proposals" else [{"requirementId": "REQ-X", "reason": "No evidence"}])
                    route.fulfill(json={"data": {"items": items, "total": 45 if kind == "proposals" else 1,
                        "start": start, "nextCursor": f"cursor-{start+20}" if kind == "proposals" and start < 40 else None}})
                else:
                    route.fulfill(json={"data": {"jobId": "JOB-TEST", "taskId": "TASK", "snapshotId": "snap",
                        "state": job_state, "data": {"resultStoreVersion": 1, "proposals": []}}})
            page.route("**/api/v1/tasks/rtl/jobs/**", api)
            def initialize():
                page.goto(f"http://127.0.0.1:{server.server_port}/test-page")
                page.evaluate("""async () => {
              localStorage.setItem('sael:last-rtl-job:P:default', JSON.stringify({jobId:'JOB-TEST',snapshotId:'snap'}));
              const {setupTaskRunner}=await import('/features/change-review/task.js');
              setupTaskRunner({projectId:'P',profileId:'default',snapshotId:'snap',session:'test',records:[]},
                ()=>null, record=>{window.reviewed=record.id});
            }""")
            initialize()
            page.locator("#ai-open").click()
            dialog = page.locator("#task-dialog")
            expect(dialog.get_by_text("Candidate 0", exact=True)).to_be_visible()
            next_page = dialog.locator("[data-result-action=next]")
            next_page.focus()
            next_page.press("Enter")
            expect(dialog.get_by_text("Candidate 20", exact=True)).to_be_visible()
            expect(next_page).to_be_focused()
            assert requests[-1]["cursor"] == ["cursor-20"]
            next_page.press("Enter")
            expect(dialog.get_by_text("Candidate 40", exact=True)).to_be_visible()
            expect(dialog.locator("[data-result-heading]")).to_be_focused()
            dialog.get_by_role("button", name="未解決", exact=True).click()
            expect(dialog.get_by_text("No evidence")).to_be_visible()
            dialog.get_by_role("button", name="候補", exact=True).click()
            expect(dialog.get_by_text("Candidate 0", exact=True)).to_be_visible()
            dialog.get_by_role("button", name="根拠を確認してレビュー").first.click()
            assert page.evaluate("window.reviewed") == "C-0"
            job_state = "canceled"
            initialize()
            page.locator("#ai-open").click()
            expect(dialog.get_by_text("Candidate 0", exact=True)).to_be_visible()
            expect(dialog.get_by_role("button", name="根拠を確認してレビュー").first).to_be_disabled()
            dialog.locator("[data-candidates]").get_by_role("button", name="次へ", exact=True).click()
            expect(dialog.get_by_text("Candidate 20", exact=True)).to_be_visible()
            expect(dialog.locator("[data-run]")).to_be_visible()
            pending = []
            page.route("**/api/v1/tasks/rtl/jobs/*/resume", lambda route: pending.append(route))
            dialog.locator("[data-run]").click()
            page.wait_for_function("document.querySelector('[data-run]').disabled")
            assert pending
            page.evaluate("window.dispatchEvent(new Event('sael:draft-saved'))")
            expect(dialog.locator("[data-summary]")).to_contain_text("旧snapshot")
            pending[0].fulfill(json={"data": {"jobId": "JOB-TEST", "state": "completed"}})
            expect(dialog.locator("[data-summary]")).to_contain_text("旧snapshot")
            expect(dialog.locator("[data-run]")).to_be_disabled()
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()
