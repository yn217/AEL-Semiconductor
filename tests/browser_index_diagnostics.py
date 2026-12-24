"""Check that an unreadable source is explained in the Workbench."""
from pathlib import Path
import shutil
import sys
import tempfile
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
import source_index


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        project = root / "project"
        shutil.copytree(ROOT / "examples" / "sync_fifo", project)
        with (project / "rtl" / "sync_fifo.sv").open("ab") as stream:
            stream.write(b"// invalid \xff\n")
        cache = root / "cache"
        cache.mkdir()
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            with patch.object(source_index, "cache_dir", return_value=cache):
                server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(channel="msedge", headless=True)
                    try:
                        page = browser.new_page()
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        page.get_by_text("ファイル", exact=True).first.click()
                        page.get_by_role("button", name="索引・契約診断").click()
                        dialog = page.get_by_role("dialog", name="索引・契約診断")
                        expect(dialog.get_by_text("Invalid UTF-8 source", exact=False).first).to_be_visible()
                        dialog.locator("[data-severity]").select_option("error")
                        expect(dialog.get_by_text("Invalid UTF-8 source", exact=False).first).to_be_visible()
                        dialog.get_by_role("button", name="閉じる").click()
                        expect(dialog).not_to_be_visible()
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join(timeout=5)


if __name__ == "__main__":
    main()
