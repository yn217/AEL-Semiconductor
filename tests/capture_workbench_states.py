"""Capture status rendering with isolated, explicitly simulated DEMO inputs."""
from pathlib import Path
import shutil
import sys
import tempfile
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
from ui_status_fixture import status_model
import serve


def main():
    out = ROOT / ".sael-cache/ui-evidence/status"
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        project = shutil.copytree(serve.PROJECT, Path(folder) / "demo",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        model = status_model(project, folder)
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.publish(model)
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                for theme in ("dark", "light"):
                    page = browser.new_page(viewport={"width": 1920, "height": 1080})
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    expect(page.locator("#spec .raw").first).to_be_attached(timeout=30000)
                    if theme == "light":
                        page.get_by_text("表示", exact=True).click()
                        page.get_by_role("button", name="☼ ライト").click()
                    page.get_by_text("検証資料", exact=True).click()
                    page.get_by_role("button", name="検証表").click()
                    for label in ("義務未登録", "FAIL 記録"):
                        page.locator("#matrix select").select_option(label=label)
                        expect(page.locator("#matrix tbody tr").first).to_be_visible()
                        page.screenshot(path=str(out / f"{theme}-{label.split()[0]}.png"))
                    page.locator("#matrix select").select_option(index=0)
                    checkpoint = model.records["VP-FIFO-001-01"]["expected"][0]
                    requirement = model.records[checkpoint["obligationRefs"][0]]["requirementId"]
                    page.locator("#matrix input[type=search]").fill(
                        requirement)
                    expect(page.locator("#matrix tbody tr").filter(has_text="stale").first).to_be_visible()
                    page.screenshot(path=str(out / f"{theme}-stale.png"))
                    page.close()
            finally:
                browser.close()
                server.shutdown()
    (out / "README.txt").write_text(
        "DEMO FIFO UI fixture. All evidence statuses are simulated; no EDA was run.\n", "utf8")


if __name__ == "__main__":
    main()
