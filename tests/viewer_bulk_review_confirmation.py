"""Focused browser check of explicit per-target bulk review confirmation."""
import argparse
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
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
                    data = ({"cards": [{"family": "COV-004", "snapshots": [
                        {"snapshotId": "metric", "axis": "PROCESSED", "status": "PUBLISHED"}]}]}
                        if "scope=scope" in route.request.url else {"scopes": [{"scopeId": "scope"}]})
                    route.fulfill(json={"data": data})
                def review(route):
                    body = route.request.post_data_json
                    op, payload = body["operation"], body["payload"]
                    if op == "page":
                        data = dict(items=[dict(target=t, version=0, state="PENDING", refs=[],
                                                bulk=dict(eligible=True, group="fixture"))
                                           for t in ("T1", "T2")], nextOffset=None, fresh=True, policy="v1")
                    elif op == "bulk-preview":
                        data = dict(previewDigest="digest", targets=["T1", "T2"],
                                    classification={"reviewKind": "REV-H009", "scope": "FIFO",
                                                    "clockDomain": "clk"}, evidence={"T1": ["ANC-SVA-A-EMPTY-REJECT"],
                                                                  "T2": ["ANC-SVA-A-EMPTY-REJECT"]})
                    elif op == "bulk-commit":
                        commits.append(payload)
                        if len(commits) == 1:
                            route.fulfill(status=503, json={"error": "retry"})
                            return
                        data = dict(applied=True, targets=["T1", "T2"], evidence={
                            "T1": ["ANC-SVA-A-EMPTY-REJECT"], "T2": ["ANC-SVA-A-EMPTY-REJECT"]})
                    else:
                        raise AssertionError(op)
                    route.fulfill(json={"data": data})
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
                selection = dialog.locator("[data-list] input")
                expect(selection).to_have_count(2)
                for box in selection.all():
                    box.check()
                dialog.locator("[data-bulk-preview]").click()
                checks = dialog.locator("[data-bulk-targets] input")
                expect(checks).to_have_count(2)
                expect(checks.nth(0)).to_be_disabled()
                expect(checks.nth(1)).to_be_disabled()
                dialog.locator("[data-bulk-targets] section").nth(0).get_by_role(
                    "button", name="根拠 ANC-SVA-A-EMPTY-REJECT").click()
                expect(checks.nth(0)).to_be_enabled()
                expect(checks.nth(1)).to_be_disabled()
                dialog.locator("[data-bulk-targets] section").nth(1).get_by_role(
                    "button", name="根拠 ANC-SVA-A-EMPTY-REJECT").click()
                expect(checks.nth(1)).to_be_enabled()
                if args.out:
                    args.out.mkdir(parents=True, exist_ok=True)
                    dialog.locator("[data-bulk-targets] section").nth(1).scroll_into_view_if_needed()
                    page.screenshot(path=str(args.out / 'bulk-evidence-fixture-dark.png'))
                    page.locator('#theme').evaluate('e => e.click()')
                    page.screenshot(path=str(args.out / 'bulk-evidence-fixture-light.png'))
                dialog.locator("[data-bulk-confirm]").check()
                commit = dialog.locator("[data-bulk-commit]")
                checks.nth(0).check()
                expect(commit).to_be_disabled()
                checks.nth(1).check()
                expect(commit).to_be_enabled()
                with page.expect_response(lambda r: r.url.endswith("/api/v1/human-review-action") and
                                          r.request.post_data_json.get("operation") == "bulk-commit"):
                    commit.click()
                expect(commit).to_be_enabled()
                with page.expect_response(lambda r: r.url.endswith("/api/v1/human-review-action") and
                                          r.request.post_data_json.get("operation") == "bulk-commit"):
                    commit.click()
                assert len(commits) == 2 and commits[0] == commits[1]
                assert commits[0]["confirmedTargets"] == ["T1", "T2"]
                dialog.locator('[data-receipt] summary').click()
                expect(dialog.locator('[data-receipt-state]')).to_contain_text('一括承認 · 2 件 · T1, T2')
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
