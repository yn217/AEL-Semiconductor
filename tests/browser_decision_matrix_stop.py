"""DT-AT-07: stopping the 2-axis matrix keeps fetched rows and leaves the rest unevaluated.

The sync_fifo fixture is small, so preview responses are rewritten in the
browser route to report a 5000-case table; the first matrix page keeps its real
rows, later pages are held until the test releases them.
"""
from pathlib import Path
import json
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve

FAKE_TOTAL = "5000"
EVIDENCE = ROOT / "evidence" / "browser"


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / "fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel="msedge", headless=True)
                    try:
                        run(browser, server.server_port)
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


def run(browser, port):
    page = browser.new_page()
    held = []
    log = []

    def respond(route, rows_from_real):
        response = route.fetch()
        data = response.json()
        start = int(parse_qs(urlparse(route.request.url).query)["start"][0])
        data["total"] = FAKE_TOTAL
        if route.request.url.count("size=100"):
            if start == 0:
                data["next"] = "1000"
            else:
                data["rows"] = []
                data["next"] = str(start + 1000)
        route.fulfill(response=response, body=json.dumps(data))

    def handler(route):
        query = parse_qs(urlparse(route.request.url).query)
        if query.get("size") == ["100"]:
            start = int(query["start"][0])
            log.append(start)
            if start in (0, 1000):
                held.append((start, route))
                return
        respond(route, True)

    page.route("**/api/v1/decision-preview?*", handler)
    page.goto(f"http://127.0.0.1:{port}/")
    page.locator("details:has(#decision-preview-open) > summary").click()
    page.locator("#decision-preview-open").click()
    dialog = page.get_by_role("dialog", name="決定表の候補評価")
    status = dialog.locator('[role=status]')
    expect(dialog.locator('tbody td button').first).to_be_visible(timeout=30000)
    stop = dialog.locator('[data-matrix-stop]')

    dialog.locator('[data-matrix-toggle]').check()
    # Before any matrix page returns: target count shown, nothing evaluated yet.
    expect(status).to_contain_text(f"対象 {FAKE_TOTAL} 件 · 評価済み なし · 未評価 1–{FAKE_TOTAL} · 評価中", timeout=30000)
    expect(stop).to_be_enabled()
    steps = [snapshot(page, dialog, status, "開始直後・最初の集計応答前", log)]
    wait_held(page, held, 0)
    release(held, 0)

    # First page evaluated: evaluated and unevaluated ranges are distinct.
    expect(status).to_contain_text(f"評価済み 1–1000 · 未評価 1001–{FAKE_TOTAL} · 評価中", timeout=30000)
    steps.append(snapshot(page, dialog, status, "1ページ目を評価後", log))
    wait_held(page, held, 1000)

    stop.click()
    # Stop applies at once, even though the second page has not answered.
    expect(status).to_contain_text("中断（残りは未評価。PASS・仕様欠落ではありません）", timeout=30000)
    text = status.inner_text()
    assert f"評価済み 1–1000 · 未評価 1001–{FAKE_TOTAL}" in text, text
    assert "評価完了" not in text and "評価中" not in text, text
    expect(stop).to_be_disabled()
    assert "部分集計" in text, text
    cells = dialog.locator('tbody td button')
    assert cells.count() >= 1, "rows fetched before the stop must stay visible"
    before = dialog.locator('tbody').inner_text()
    steps.append(snapshot(page, dialog, status, "停止直後（2ページ目は未応答）", log))
    dialog.screenshot(path=str(EVIDENCE / "decision-matrix-stop-stopped.png"))

    # The late response arrives after the stop and must not change anything.
    release(held, 1000)
    page.wait_for_timeout(500)
    assert status.inner_text() == text
    assert dialog.locator('tbody').inner_text() == before
    assert log == [0, 1000], log
    steps.append(snapshot(page, dialog, status, "遅延応答の後", log))
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "decision-matrix-stop-probe.json").write_text(json.dumps({
        "fixture": "examples/sync_fifo",
        "browser": f"msedge {browser.version}",
        "fakeTotal": int(FAKE_TOTAL),
        "requestStarts": log,
        "steps": steps,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    page.close()


def snapshot(page, dialog, status, label, log):
    return {
        "step": label,
        "status": status.inner_text(),
        "cellCount": dialog.locator('tbody td button').count(),
        "requestStarts": list(log),
    }


def wait_held(page, held, start):
    for _ in range(300):
        if any(s == start for s, _ in held):
            return
        page.wait_for_timeout(100)
    raise AssertionError(f"matrix request {start} never issued")


def release(held, start):
    for item in list(held):
        if item[0] == start:
            held.remove(item)
            response = item[1].fetch()
            data = response.json()
            data["total"] = FAKE_TOTAL
            if start == 0:
                data["next"] = "1000"
            else:
                data["rows"] = []
                data["next"] = "2000"
            item[1].fulfill(response=response, body=json.dumps(data))


if __name__ == "__main__":
    main()
