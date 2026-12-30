"""Browser check of source comparison in the human review queue."""
from pathlib import Path
import json
import os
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
                def dashboard(route):
                    query = route.request.url
                    data = ({"cards": [{"family": "COV-004", "snapshots": [{"snapshotId": "metric", "axis": "PROCESSED", "status": "PUBLISHED"}]}]}
                            if "scope=scope" in query else {"scopes": [{"scopeId": "scope"}]})
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"data": data}))
                approved = False
                def review(route):
                    request = route.request.post_data_json
                    if request['operation'] in ('sample-create', 'sample-read'):
                        sample = dict(id='a' * 64, method='sha256-rank-v1', populationCount=2, seed='seed',
                                      actor='alice', sample=['T'], results=[dict(target='T', state='PENDING')])
                        route.fulfill(status=200, content_type="application/json", body=json.dumps({"data": sample}))
                        return
                    data = {"items": [{"target": "T", "state": "APPROVED" if approved else "PENDING", "version": 1 if approved else 0,
                                       "refs": ["ANC-SVA-A-EMPTY-REJECT"], "missingEvidence": ["EXECUTION"],
                                       "roles": ["reviewer"], "queue": {"blocked": True, "dependencies": [
                                           {"target": "UPSTREAM", "state": "PENDING"}]}}],
                            "nextOffset": None, "policy": "fixture",
                            "fresh": True}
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
                dialog.locator('[data-audit] summary').click()
                dialog.locator('[data-actor]').fill('alice')
                dialog.locator('[data-audit-seed]').fill('seed')
                dialog.locator('[data-audit-size]').fill('1')
                dialog.locator('[data-audit-create]').click()
                expect(dialog.locator('[data-audit-status]')).to_contain_text('母集団 2')
                expect(dialog.locator('[data-audit-results]')).to_contain_text('T · PENDING')
                dialog.locator("[data-list] button").first.click(timeout=30000)
                expect(dialog.locator("[data-excerpt]")).to_contain_text("ANC-SVA-A-EMPTY-REJECT", timeout=15000)
                expect(dialog.locator('[data-target-heading]')).to_contain_text('T · 版 0 · PENDING')
                expect(dialog.locator('[data-target-warnings]')).to_contain_text('必須根拠の不足 · EXECUTION')
                expect(dialog.locator('[data-target-warnings]')).to_contain_text('UPSTREAM (PENDING)')
                if output := os.environ.get('SAEL_UI_EVIDENCE'):
                    directory = Path(output)
                    directory.mkdir(parents=True, exist_ok=True)
                    dialog.screenshot(path=str(directory / 'dark.png'))
                    page.locator('body').evaluate("body => body.classList.add('light')")
                    dialog.screenshot(path=str(directory / 'light.png'))
                expect(dialog.locator("[data-commit]")).to_be_disabled()
                dialog.locator('[data-reason]').fill('local draft')
                page.evaluate("""() => window.dispatchEvent(new StorageEvent('storage', {
                  key:'sael:work-change:v1',newValue:JSON.stringify({version:1,nonce:'other-tab'})
                }))""")
                dialog.locator('[data-preview]').click()
                expect(dialog.locator('[data-status]')).to_contain_text('一覧を再取得')
                expect(dialog.locator('[data-reason]')).to_have_value('local draft')
                expect(dialog.locator('[data-commit]')).to_be_disabled()
                page.reload()
                button = page.locator('#human-review-open')
                expect(button).to_be_attached(timeout=30000)
                for menu in button.locator('xpath=ancestor::details').all():
                    if not menu.evaluate('e => e.open'):
                        menu.locator('summary').first.click()
                button.click()
                dialog = page.get_by_role('dialog', name='人間レビュー')
                dialog.locator('[data-list] button').first.click(timeout=30000)
                expect(dialog.locator('[data-reason]')).to_have_value('local draft')
                approved = True
                page.reload()
                button = page.locator('#human-review-open')
                expect(button).to_be_attached(timeout=30000)
                for menu in button.locator('xpath=ancestor::details').all():
                    if not menu.evaluate('e => e.open'):
                        menu.locator('summary').first.click()
                button.click()
                dialog = page.get_by_role('dialog', name='人間レビュー')
                dialog.locator('[data-list] button').first.click(timeout=30000)
                dialog.locator('[data-reopen]').click()
                expect(dialog.locator('[data-decision]')).to_have_value('REOPEN')
                dialog.locator('[data-reason]').fill('')
                dialog.locator('[data-preview]').click()
                expect(dialog.locator('[data-status]')).to_contain_text('訂正理由')
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
