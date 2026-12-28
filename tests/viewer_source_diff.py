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
        rtl = project / "rtl/sync_fifo.sv"
        original = rtl.read_bytes() + b"\n// " + b"A" * 8000 + b"\n"
        rtl.write_bytes(original)
        git("init")
        git("add", "project/rtl/sync_fifo.sv")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "-m", "baseline")
        rtl.write_bytes(original.replace(b"!full", b"full").replace(b"A" * 8000, b"B" * 8000))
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
                    page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state="attached", timeout=7000)
                    page.locator("details:has(#diff-open) > summary").click()
                    page.locator("#diff-open").click()
                    dialog = page.locator("#source-diff-dialog")
                    dialog.wait_for(state="visible", timeout=8000)
                    dialog.locator("[data-file]").select_option("ART-RTL")
                    dialog.get_by_role("button", name="比較する").click()
                    expect(dialog.locator(".diff-cell.removed").first).to_contain_text("!full")
                    expect(dialog.locator(".diff-cell.added").first).to_contain_text("full")
                    expect(dialog.locator(".diff-cell.removed .diff-change-marker").first).to_have_text("−")
                    expect(dialog.locator(".diff-cell.added .diff-change-marker").first).to_have_text("+")
                    expect(dialog.locator("[data-status]")).to_contain_text("範囲比較")
                    dialog.get_by_role("button", name="長行の続きを表示").first.click()
                    columns = page.locator("#source-diff-columns-dialog")
                    expect(columns).to_be_visible()
                    # Closing the parent externally must cancel and dismiss its child.
                    dialog.evaluate("el => el.close()")
                    expect(columns).not_to_be_visible()
                    browser.close()
            finally:
                server.shutdown()
                thread.join(timeout=2)


if __name__ == "__main__":
    main()
