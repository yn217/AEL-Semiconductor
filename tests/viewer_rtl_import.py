from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with TemporaryDirectory() as tmp:
        project = Path(tmp) / "project"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "*.sqlite3"))
        source = project / "rtl/extra.sv"
        source.write_text("module extra; endmodule\n", encoding="utf8")
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator('details:has(#project-open) > summary').click()
                page.locator("#project-open").click()
                page.get_by_role("button", name="RTL原文を登録").click()
                dialog = page.get_by_role("dialog", name="RTL原文の登録")
                dialog.locator("[data-files]").fill("rtl/extra.sv")
                dialog.locator("[data-preview]").click()
                expect(dialog.locator("[data-results]")).to_contain_text("解析順に未追加")
                dialog.locator("[data-confirm]").check()
                dialog.locator("[data-save]").click()
                expect(dialog).not_to_be_visible(timeout=30000)
                assert source.read_text(encoding="utf8") == "module extra; endmodule\n"
                assert list((project / ".sael/imports").rglob("ART-RTL-*.json"))
                page.locator('details:has(#project-open) > summary').click()
                page.locator("#project-open").click()
                page.get_by_role("button", name="解析順にRTLを追加").click()
                dialog = page.get_by_role("dialog", name="解析順にRTLを追加")
                dialog.locator("[data-files]").fill("rtl/extra.sv")
                dialog.get_by_role("button", name="変更を確認").click()
                expect(dialog.locator("[data-order]")).to_contain_text("rtl/extra.sv")
                dialog.locator("[data-confirm]").check()
                dialog.locator("[data-save]").click()
                expect(dialog).not_to_be_visible(timeout=30000)
                import json
                config = json.loads((project / "sael.project.yaml").read_text(encoding="utf8"))
                assert config["profiles"][0]["orderedSources"][-1] == "rtl/extra.sv"

            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
