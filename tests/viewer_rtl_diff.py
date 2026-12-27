"""Check the RTL syntax comparison in an isolated Git project."""
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with TemporaryDirectory() as tmp:
        project = Path(tmp) / "fifo"
        shutil.copytree(serve.PROJECT, project, ignore=shutil.ignore_patterns(".sael-cache"))
        rtl = project / "rtl/sync_fifo.sv"
        def git(*args):
            subprocess.run(["git", "-C", str(project), *args], check=True, capture_output=True)
        git("init")
        git("add", "-f", "rtl/sync_fifo.sv")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
        text = rtl.read_text("utf8")
        assert "!full" in text
        rtl.write_text(text.replace("!full", "full", 1), encoding="utf8")
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator("details:has(#diff-open) > summary").click()
                page.locator("#diff-open").click()
                dialog = page.locator("#source-diff-dialog")
                dialog.locator("[data-file]").select_option("ART-RTL")
                dialog.get_by_role("button", name="RTL 構文を比較").click()
                expect(dialog.locator("[data-status]")).to_contain_text("構文変更候補")
                expect(dialog.locator("[data-rows]")).to_contain_text("ContinuousAssign")
            finally:
                browser.close()
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
