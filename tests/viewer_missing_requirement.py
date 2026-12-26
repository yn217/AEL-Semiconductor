"""Browser regression for explicit selection when a bookmarked requirement is missing."""
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit
import os
import shutil
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        project = shutil.copytree(serve.PROJECT, Path(tmp) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.daemon_threads = True
            server.project = project
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                base = f"http://127.0.0.1:{server.server_port}/"
                page.goto(base + "#req=REQ-MISSING-TEST")
                dialog = page.get_by_role("dialog", name="要求の復元を確認")
                expect(dialog).to_be_visible(timeout=30000)
                expect(dialog).to_contain_text("REQ-MISSING-TEST")
                assert parse_qs(urlsplit(page.url).fragment)["req"] == ["REQ-MISSING-TEST"]
                evidence = os.environ.get("SAEL_EVIDENCE_DIR")
                if evidence:
                    out = Path(evidence); out.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(out / "missing-requirement-dark.png"))
                # Neither Escape nor an unknown ID may silently open a different requirement.
                page.keyboard.press("Escape")
                expect(dialog).to_be_visible()
                dialog.get_by_role("textbox", name="要求 ID").fill("REQ-DOES-NOT-EXIST")
                dialog.get_by_role("button", name="指定した要求を開く").click()
                expect(dialog.get_by_role("status")).to_contain_text("要求を確認できません")
                assert parse_qs(urlsplit(page.url).fragment)["req"] == ["REQ-MISSING-TEST"]
                dialog.get_by_role("textbox", name="要求 ID").fill("REQ-FIFO-002")
                dialog.get_by_role("button", name="指定した要求を開く").click()
                expect(dialog).not_to_be_visible(timeout=30000)
                expect(page.locator("#jump")).to_have_value("REQ-FIFO-002", timeout=30000)
                expect(page.locator("#spec [data-source-line]").first).to_be_attached(timeout=30000)
                page.wait_for_function("location.hash.includes('req=REQ-FIFO-002')", timeout=30000)
                if evidence:
                    page.locator("details:has(#theme) > summary").click()
                    page.locator("#theme").click()
                    page.locator("details:has(#theme) > summary").click()
                    page.goto(base + "#req=REQ-MISSING-TEST")
                    expect(page.get_by_role("dialog", name="要求の復元を確認")).to_be_visible(timeout=30000)
                    page.screenshot(path=str(out / "missing-requirement-light.png"))
                page.close()
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
