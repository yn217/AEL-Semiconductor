"""Focused browser check for Git source comparison."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        project = shutil.copytree(serve.PROJECT, root / "project",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        def git(*args):
            subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
        git("init")
        git("add", "project/rtl/sync_fifo.sv")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "-m", "baseline")
        rtl = project / "rtl/sync_fifo.sv"
        rtl.write_bytes(rtl.read_bytes().replace(b"!full", b"full"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel="msedge", headless=True)
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("details:has(#diff-open) > summary").click()
                    page.locator("#diff-open").click()
                    dialog = page.locator("#source-diff-dialog")
                    dialog.locator("[data-file]").select_option("ART-RTL")
                    dialog.get_by_role("button", name="比較する").click()
                    expect(dialog.locator(".diff-cell.removed").first).to_contain_text("!full")
                    expect(dialog.locator(".diff-cell.added").first).to_contain_text("full")
                    expect(dialog.locator(".diff-cell.removed .diff-change-marker").first).to_have_text("−")
                    expect(dialog.locator(".diff-cell.added .diff-change-marker").first).to_have_text("+")
                    expect(dialog.locator("[data-status]")).to_contain_text("範囲比較")
                    browser.close()
            finally:
                server.shutdown()
                thread.join(timeout=2)


if __name__ == "__main__":
    main()
