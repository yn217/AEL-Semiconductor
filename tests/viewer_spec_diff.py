"""Check requirement-ID movement in the Workbench Git comparison."""
from pathlib import Path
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
        project = Path(tmp) / "project"
        subprocess.run([sys.executable, str(ROOT / "sael.py"), "init", "--root", str(project)],
                       check=True, capture_output=True)
        spec = project / "specs/sael_gate.md"
        first, second = "## REQ-GATE-001 Gate\n\nFirst.\n", "## REQ-GATE-002 Other\n\nSecond.\n"
        spec.write_text(first + "\n" + second, encoding="utf8")
        def git(*args):
            subprocess.run(["git", "-C", str(project), *args], check=True, capture_output=True)
        git("init")
        git("add", "-f", "specs/sael_gate.md")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
        spec.write_text(second + "\n" + first, encoding="utf8")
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
                dialog.locator("[data-file]").select_option("ART-SPEC")
                dialog.get_by_role("button", name="仕様 ID を比較").click()
                expect(dialog.locator("[data-rows]")).to_contain_text("REQ-GATE-001 · move")
            finally:
                browser.close()
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
