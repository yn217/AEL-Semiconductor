"""Focused browser check of the local RTL semantic comparison."""
from pathlib import Path
import shutil
import sys
import tempfile
import threading
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve
import model_loader
import reviews


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        project = shutil.copytree(serve.PROJECT, Path(tmp) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        # Simulated reviewer approval exists only in the isolated test fixture.
        model = model_loader.load(project)
        reviews.write(project, model, "/api/v1/reviews", dict(expectedSnapshotId=model.snapshot_id,
            profileId=model.profile, targetId="TR-RTL-003-A", targetDigest=model.target_digest("TR-RTL-003-A"),
            decision="approved", reason="Isolated browser test fixture"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.daemon_threads = True
            server.project = project
            threading.Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                button = page.locator("#rtl-semantic-review-open")
                expect(button).to_be_attached(timeout=30000)
                for menu in button.locator("xpath=ancestor::details").all():
                    if not menu.evaluate("e => e.open"):
                        menu.locator("summary").first.click()
                button.click()
                dialog = page.get_by_role("dialog", name="RTL 意味レビュー")
                dialog.locator("[data-trace]").fill("TR-RTL-003-A")
                dialog.locator("[data-instance]").fill("top.u_fifo")
                dialog.locator("[data-open] button").click()
                expect(dialog.locator("[data-spec] pre")).not_to_have_text("取得中…", timeout=15000)
                expect(dialog.locator("[data-rtl] > pre")).not_to_have_text("取得中…", timeout=15000)
                try:
                    expect(dialog.locator("[data-status]")).to_contain_text("LINKED")
                except AssertionError:
                    print("SEMANTIC STATUS", ascii(dialog.locator("[data-status]").inner_text()))
                    raise
                expect(dialog.locator("[data-rtl]")).to_contain_text("UNKNOWN")
                expect(dialog.locator('[data-state] option[value="MATCH"]')).to_be_disabled()
                expect(dialog.locator("[data-save]")).to_be_disabled()
                expect(dialog.locator("[data-rtl] > pre")).not_to_contain_text("取得できません")
                dialog.locator("[data-aspect]").select_option("guard")
                dialog.locator("[data-state]").select_option("PARTIAL")
                dialog.locator("[data-reason]").fill("Fixture guard comparison")
                dialog.locator("[data-confirm]").check()
                with page.expect_response(lambda r: r.url.endswith("/api/v1/rtl-semantic-review")
                                          and r.request.method == "POST") as response:
                    dialog.locator("[data-save]").click()
                assert response.value.status == 200
                expect(dialog.locator("[data-status]")).to_contain_text("記録しました", timeout=30000)
                expect(dialog.locator("[data-aspect]")).to_have_value("guard")
                expect(dialog.locator("[data-state]")).to_have_value("PARTIAL")
                expect(dialog.locator("[data-reason]")).to_have_value("Fixture guard comparison")
                dialog.locator(":scope > details > summary").click()
                dialog.locator("[data-artifact]").select_option("ART-RTL")
                dialog.locator("[data-module]").fill("sync_fifo")
                dialog.locator("[data-reverse] button").last.click()
                expect(dialog.locator("[data-reverse-status]")).to_contain_text("構文範囲のみ", timeout=30000)
                expect(dialog.locator("[data-reverse-list]")).to_contain_text("TR-RTL-003-A")
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
