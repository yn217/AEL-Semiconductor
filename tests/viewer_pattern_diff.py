"""Verify field-level Git pattern comparison in the Workbench."""
import json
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
        path = next((project / ".sael/patterns").glob("*.json"))
        def git(*args):
            subprocess.run(["git", "-C", str(project), *args], check=True, capture_output=True)
        git("init")
        git("add", "-f", path.relative_to(project).as_posix())
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
        data = json.loads(path.read_text("utf8"))
        data["expected"][0]["expected"] = "Updated expected value"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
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
                dialog.locator("[data-pattern]").fill(data["id"])
                dialog.get_by_role("button", name="パタン項目を比較").click()
                expect(dialog.locator("[data-rows]")).to_contain_text("Updated expected value")
                expect(dialog.locator("[data-rows]")).to_contain_text("/expected/")
            finally:
                browser.close()
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
