"""Focused browser check that a changed link (trace) is compared against the Git version."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve

TRACE = "TR-RTL-003-B"
NEW_RATIONALE = "関連付けの根拠を更新済み"


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        project = shutil.copytree(serve.PROJECT, root / "project",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        def git(*args):
            subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
        git("init")
        git("add", "-f", "project/.sael/traces")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "-m", "baseline")
        path = project / ".sael" / "traces" / f"{TRACE}.json"
        data = json.loads(path.read_text("utf8"))
        data["rationale"] = NEW_RATIONALE
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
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
                    dialog.locator("[data-trace]").fill(TRACE)
                    dialog.get_by_role("button", name="関連付けを比較").click()
                    expect(dialog.locator("[data-rows]")).to_contain_text(NEW_RATIONALE)
                    expect(dialog.locator("[data-status]")).to_contain_text(TRACE)
                    browser.close()
            finally:
                server.shutdown()
                thread.join(timeout=2)


if __name__ == "__main__":
    main()
