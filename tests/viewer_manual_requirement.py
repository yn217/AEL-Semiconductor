"""Isolated manual source-to-requirement draft workflow."""
from pathlib import Path
from threading import Thread
import hashlib
import os
import shutil
import sys
import tempfile
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    project = shutil.copytree(serve.PROJECT, Path(tmp) / "fixture",
                              ignore=shutil.ignore_patterns(".sael-cache"))
    source = project / "specs/fifo.md"
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = project
        Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            row = page.locator('#spec .raw[data-line="39"]')
            expect(row).to_be_attached()
            if os.environ.get("SAEL_UI_EVIDENCE"):
                evidence = Path(os.environ["SAEL_UI_EVIDENCE"])
                evidence.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=evidence / "manual-dark.png")
                page.locator("#theme").click()
                page.screenshot(path=evidence / "manual-light.png")
                page.locator("#theme").click()
            row.evaluate("""row => {
              const walker=document.createTreeWalker(row,NodeFilter.SHOW_TEXT);
              let node;
              while((node=walker.nextNode()))
                if(!row.firstChild.contains(node)&&node.textContent.trim().length>3)break;
              const range=document.createRange();
              range.setStart(node,0);range.setEnd(node,3);
              const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);
            }""")
            page.locator("#manual-requirement").click()
            dialog = page.locator("#manual-requirement-dialog")
            expect(dialog).to_be_visible()
            dialog.locator('[name="id"]').fill("REQ-MANUAL-TEST")
            dialog.locator('[name="title"]').fill("Manual draft")
            dialog.locator('[name="condition"]').fill("default")
            for key, value in {"condition":"full", "expected":"no write",
                               "timing":"same cycle", "observables":"wr_accept"}.items():
                dialog.locator(f"[data-{key}]").fill(value)
            dialog.locator('[name="reason"]').fill("原文確認")
            dialog.locator("[data-preview]").click()
            if os.environ.get("SAEL_UI_EVIDENCE"):
                page.screenshot(path=evidence / "manual-dialog.png")
            expect(dialog.locator("[data-save]")).to_be_disabled()
            dialog.locator("[data-confirm]").check()
            with page.expect_response(lambda r: r.url.endswith("/api/v1/manual-requirements")) as event:
                dialog.locator("[data-save]").click()
            assert event.value.status == 200, event.value.text()
            expect(dialog.locator("[data-status]")).to_contain_text("保存しました")
            assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
            assert list((project / ".sael/requirements").rglob("REQ-MANUAL-TEST.json"))
        finally:
            browser.close()
            server.shutdown()
