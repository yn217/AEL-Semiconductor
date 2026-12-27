"""AT-027: editing a reviewed requirement's source requires renewed review."""
from pathlib import Path
from shutil import copytree, ignore_patterns
from tempfile import TemporaryDirectory
from threading import Thread
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve

TARGET = "TR-RTL-003-A"


def open_review(page):
    page.locator("#jump").select_option("REQ-FIFO-003-A")
    page.locator("#review-open").click()
    page.locator("#review-target").select_option(TARGET)


def main():
    with TemporaryDirectory() as folder:
        project = copytree(serve.PROJECT, Path(folder) / "fifo",
                           ignore=ignore_patterns(".sael-cache", ".sael-workbench"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel="msedge", headless=True)
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    open_review(page)
                    page.locator("#review-reason").fill("旧版での承認を試行")
                    page.locator("#review-confirm").check()
                    # A source update after the dialog opened must reject the
                    # old write and expose the new version for inspection.
                    spec = project / "specs/fifo.md"
                    original = spec.read_bytes()
                    before = server.state.versions[0].snapshot_id
                    spec.write_bytes(original + b"\n<!-- concurrent edit -->\n")
                    server.state.refresh()
                    assert server.state.versions[0].snapshot_id != before
                    with page.expect_response(lambda r: r.request.method == "POST") as conflict:
                        page.locator("#review-approve").click()
                    assert conflict.value.status == 409, conflict.value.text()
                    expect(page.locator("#review-status")).to_contain_text("409 版競合")
                    expect(page.locator("#review-reload")).to_be_visible()
                    expect(page.locator("#review-approve")).to_be_disabled()
                    assert TARGET not in server.state.versions[0].reviews
                    spec.write_bytes(original)
                    server.state.refresh()
                    page.reload()
                    open_review(page)
                    page.locator("#review-reason").fill("Full時の書き込み受付条件を確認")
                    page.locator("#review-confirm").check()
                    with page.expect_response(lambda r: r.request.method == "POST") as response:
                        page.locator("#review-approve").click()
                    assert response.value.status == 200, response.value.text()
                    expect(page.locator("#review-status")).to_contain_text("保存しました")
                    old = server.state.versions[0]
                    old_review = old.reviews[TARGET]
                    # An independent link in the same specification keeps its
                    # own approval after the edit.
                    page.reload()
                    page.locator("#jump").select_option("REQ-FIFO-001")
                    expect(page.locator("#status")).to_contain_text("REQ-FIFO-001")
                    expect(page.locator("#review-open")).to_be_enabled()
                    page.locator("#review-open").click()
                    page.locator("#review-target").select_option("TR-RTL-001")
                    page.locator("#review-reason").fill("独立したデータ順序を確認")
                    page.locator("#review-confirm").check()
                    with page.expect_response(lambda r: r.request.method == "POST") as independent:
                        page.locator("#review-approve").click()
                    assert independent.value.status == 200, independent.value.text()
                    expect(page.locator("#review-status")).to_contain_text("保存しました")
                    independent_review = server.state.versions[0].reviews["TR-RTL-001"]["id"]
                    original = spec.read_bytes()
                    phrase = "wr_enが1でもwriteを受理しない".encode()
                    changed = original.replace(phrase, "wr_enが1でもwriteを受け付けない".encode(), 1)
                    assert changed != original
                    spec.write_bytes(changed)
                    server.state.refresh()
                    current = server.state.versions[0]
                    assert current.snapshot_id != old.snapshot_id
                    assert TARGET not in current.reviews
                    assert current.records[old_review["id"]]["decision"] == "approved"
                    assert current.reviews["TR-RTL-001"]["id"] == independent_review
                    page.reload()
                    open_review(page)
                    expect(page.locator("#review-preview")).to_contain_text("要再確認")
                    expect(page.locator("#review-approve")).to_be_disabled()
                    page.locator("#review-history summary").click()
                    expect(page.locator("#review-history")).to_contain_text("Full時の書き込み受付条件を確認")
                    page.locator("#review-close").click()
                    page.locator("#jump").select_option("REQ-FIFO-001")
                    expect(page.locator("#status")).to_contain_text("REQ-FIFO-001")
                    expect(page.locator("#review-open")).to_be_enabled()
                    page.locator("#review-open").click()
                    page.locator("#review-target").select_option("TR-RTL-001")
                    expect(page.locator("#review-preview")).to_contain_text("承認済み")
                    browser.close()
            finally:
                server.shutdown()
                thread.join()
    print("AT-027: source edit invalidates approval and retains review history")


if __name__ == "__main__":
    main()
