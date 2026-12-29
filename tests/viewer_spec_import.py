"""Exercise the specification import preview and explicit save in an isolated project."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve


def main():
    with TemporaryDirectory() as tmp:
        project = Path(tmp) / "project"
        subprocess.run([sys.executable, str(ROOT / "sael.py"), "init", "--root", str(project)],
                       check=True, capture_output=True)
        source = project / "specs/extra.md"
        source.write_text("## REQ-EXTRA-001 Gate\n\nAccept when enabled.\n", encoding="utf8")
        original = source.read_bytes()
        source_bytes = {path: path.read_bytes()
                        for folder in (project / "specs", project / "rtl")
                        for path in folder.rglob("*") if path.is_file()}
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page()
                origin = f"http://127.0.0.1:{server.server_port}/"
                external = []
                def local_only(route):
                    if route.request.url.startswith(origin):
                        route.continue_()
                    else:
                        external.append(route.request.url)
                        route.abort()
                page.route("**/*", local_only)
                page.goto(origin)
                page.locator('details.command-menu:has(#project-open) > summary').click()
                page.locator("#project-open").click()
                page.get_by_role("button", name="仕様書を追加").click()
                dialog = page.get_by_role("dialog", name="仕様書の取り込み")
                dialog.locator("[data-files]").fill("specs/extra.md")
                dialog.get_by_role("button", name="プレビュー").click()
                expect(dialog).to_contain_text("REQ-EXTRA-001")
                expect(dialog.get_by_role("button", name="草案を保存")).to_be_disabled()
                dialog.get_by_role("checkbox").check()
                dialog.get_by_role("button", name="草案を保存").click()
                expect(dialog).to_have_count(0, timeout=30000)
                assert "REQ-EXTRA-001" in model_loader.load(project).records
                assert source.read_bytes() == original
                assert all(path.read_bytes() == data for path, data in source_bytes.items())
                assert not external, external
            finally:
                browser.close()
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
