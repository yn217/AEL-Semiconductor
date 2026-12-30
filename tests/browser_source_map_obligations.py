"""Headless source coverage map check using an isolated FIFO workbench."""
from pathlib import Path
import os
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import expect, sync_playwright
import serve
import extraction_perspectives
import perspective_workbench
from source_coverage_store import SourceCoverageStore
from unit.test_source_coverage_ledger import scope, unit, entry
from unit.test_pdf_text_location import pdf_bytes
import hashlib
from browser_spec_edit_review import open_command


def main():
    with TemporaryDirectory() as temp:
        project = shutil.copytree(ROOT / "examples/sync_fifo", Path(temp) / "fifo",
                                  ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            version = server.state.versions[0]
            locator = dict(kind="PDF_BBOX", page=1, bbox=[10, 20, 50, 60], coordinateSystem="PDF_BOTTOM_LEFT")
            ledger = scope([unit("P1")], [entry("E1", occurrenceId="O1", locator=locator)],
                           snapshotId=version.snapshot_id, profileId=version.profile)
            raw = pdf_bytes(rotation=90)
            (project / "source.pdf").write_bytes(raw)
            ledger["documents"][0].update(relativePath="source.pdf", sha256=hashlib.sha256(raw).hexdigest())
            directory = project / ".sael/coverage"
            directory.mkdir(parents=True, exist_ok=True)
            store = SourceCoverageStore(directory / "source.sqlite3")
            store.save_scope(ledger, "test", "fixture")
            store.close()
            db = sqlite3.connect(directory / "perspectives.sqlite3")
            db.executescript(perspective_workbench.SCHEMA)
            saved = SourceCoverageStore(directory / "source.sqlite3", readonly=True)
            current = saved.load_scope("COV")
            saved.close()
            result = dict(scopeId="COV", occurrenceId="O1", perspectiveId="PER-001", perspectiveRevision=1,
                          inputDigest="h", processingState="COMPLETE", disposition="EXTRACTED",
                          reviewState="PENDING", requirementRefs=["R1"],
                          sourceEvidence=[dict(quote="read", locatorRef="L1")])
            perspective_workbench.import_results(db, current, extraction_perspectives.common_library(),
                                                  [result], dict(O1=dict(hash="h", text="read")))
            db.close()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(headless=True, executable_path=os.environ.get("CHROMIUM_EXECUTABLE"),
                                                 channel=None if os.environ.get("CHROMIUM_EXECUTABLE") else "msedge")
                    try:
                        page = browser.new_page()
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        open_command(page, "原文 Coverage Map")
                        dialog = page.get_by_role("dialog", name="原文 Coverage Map")
                        with page.expect_response(lambda r: "state=PARTIAL" in r.url) as filtered:
                            dialog.locator("[data-state]").select_option("PARTIAL")
                        assert filtered.value.status == 200
                        expect(dialog.locator("[data-status]")).to_contain_text("0 件")
                        with page.expect_response(lambda r: "state=" not in r.url and "source-coverage-map?" in r.url):
                            dialog.locator("[data-state]").select_option("")
                        expect(dialog.locator("[data-rows] button").first).to_be_visible()
                        if os.environ.get("SAEL_SOURCE_MAP_EVIDENCE"):
                            evidence = Path(os.environ["SAEL_SOURCE_MAP_EVIDENCE"])
                            evidence.mkdir(parents=True, exist_ok=True)
                            for theme in ("light", "dark"):
                                if page.evaluate("document.body.classList.contains('light')") != (theme == "light"):
                                    page.locator("#theme").evaluate("button => button.click()")
                                dialog.screenshot(path=str(evidence / (theme + ".png")))
                        with page.expect_response(lambda r: "obligations=E1" in r.url) as response:
                            dialog.locator("[data-rows] button").first.click()
                        assert response.value.status == 200, response.value.text()
                        expect(dialog.locator("[data-obligation-summary]")).to_contain_text("処理 1/30")
                        expect(dialog.locator("[data-obligation]")).to_contain_text("R1")
                        expect(dialog.locator("[data-original] img")).to_have_attribute("alt", "原本PDF p.1")
                        dialog.get_by_label("PDF拡大率").fill("200")
                        expect(dialog.locator("[data-original]")).to_contain_text("200%")
                        dialog.get_by_role("button", name="原文を広く表示").click()
                        expect(dialog.get_by_role("button", name="分割表示に戻す")).to_be_visible()
                        dialog.get_by_role("button", name="分割表示に戻す").click()
                        if os.environ.get("SAEL_PDF_MAP_EVIDENCE"):
                            evidence = Path(os.environ["SAEL_PDF_MAP_EVIDENCE"])
                            evidence.mkdir(parents=True, exist_ok=True)
                            for theme in ("light", "dark"):
                                if page.evaluate("document.body.classList.contains('light')") != (theme == "light"):
                                    page.locator("#theme").evaluate("button => button.click()")
                                dialog.screenshot(path=str(evidence / (theme + ".png")))
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()
    print("Source coverage map evidence: PASS")


if __name__ == "__main__":
    main()
