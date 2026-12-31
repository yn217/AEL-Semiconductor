"""Focused UI test of explicit save-and-next across a review page boundary."""
from pathlib import Path
import json
import shutil
import sys
import tempfile
import threading
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        project = shutil.copytree(serve.PROJECT, Path(tmp) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.daemon_threads = True
            server.project = project
            threading.Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                commits = []
                def dashboard(route):
                    data = ({"cards": [{"family": "COV-004", "snapshots": [{"snapshotId": "metric", "axis": "PROCESSED", "status": "PUBLISHED"}]}]}
                            if "scope=scope" in route.request.url else {"scopes": [{"scopeId": "scope"}]})
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"data": data}))
                def review(route):
                    body = route.request.post_data_json
                    op, payload = body["operation"], body["payload"]
                    if op == "page":
                        second = bool(payload["offset"])
                        data = dict(items=[dict(target="T2" if second else "T1", version=0, state="PENDING", refs=[])],
                                    nextOffset=None if second else 50, fresh=True, policy="v1")
                    elif op == "preview":
                        data = dict(previewDigest="digest", state="APPROVED")
                    elif op == "receipt":
                        data = dict(found=False)
                    elif op == "commit":
                        commits.append(payload["key"])
                        if len(commits) == 1:
                            route.fulfill(status=409, content_type="application/json", body='{"error":"retry"}')
                            return
                        data = dict(version=1, state="APPROVED")
                    else:
                        raise AssertionError(op)
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"data": data}))
                page.route("**/api/v1/coverage-dashboard?*", dashboard)
                page.route("**/api/v1/human-review-action", review)
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                button = page.locator("#human-review-open")
                expect(button).to_be_attached(timeout=30000)
                for menu in button.locator("xpath=ancestor::details").all():
                    if not menu.evaluate("e => e.open"):
                        menu.locator("summary").first.click()
                button.click()
                dialog = page.get_by_role("dialog", name="人間レビュー")
                dialog.locator("[data-list] button").first.click(timeout=30000)
                dialog.locator("[data-actor]").fill("reviewer")
                dialog.locator("[data-reason]").fill("checked")
                dialog.locator("[data-undo]").click()
                expect(dialog.locator("[data-reason]")).to_have_value("")
                dialog.locator("[data-redo]").click()
                expect(dialog.locator("[data-reason]")).to_have_value("checked")
                dialog.locator("[data-preview]").click()
                advance = dialog.locator("[data-commit-next]")
                expect(advance).to_be_enabled()
                advance.click()
                expect(dialog.locator("[data-detail]")).to_contain_text("T1")
                expect(advance).to_be_enabled()
                advance.click()
                expect(dialog.locator('[data-list] button[aria-current="true"]')).to_contain_text("T2")
                expect(dialog.locator('[data-list] button[aria-current="true"]')).to_be_focused()
                dialog.locator('[data-receipt] summary').click()
                expect(dialog.locator('[data-receipt-state]')).to_contain_text('T1 · 版 1 · APPROVED')
                assert len(commits) == 2 and commits[0] == commits[1]
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
