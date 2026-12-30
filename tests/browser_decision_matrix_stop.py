"""DT-AT-07: stop on a real multi-page fixture and reject a late response."""
from pathlib import Path
import json
import os
import platform
import subprocess
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve

TOTAL = "216"
EVIDENCE = Path(os.environ.get("SAEL_EVIDENCE_DIR", ROOT / "evidence" / "browser"))


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / "fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        fixture = project / "analysis" / "decision-table-preview.json"
        table = json.loads(fixture.read_text(encoding="utf-8"))
        table["axes"].append({"id": "scenario", "partitions": [{"id": f"s{i}"} for i in range(9)]})
        fixture.write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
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

    def handler(route):
        query = parse_qs(urlparse(route.request.url).query)
        if query.get("size") == ["100"]:
            start = int(query["start"][0])
            log.append(start)
            if start in (0, 100):
                held.append((start, route))
                return
        route.continue_()

    page.route("**/api/v1/decision-preview?*", handler)
    page.goto(f"http://127.0.0.1:{port}/")
    page.locator("details:has(#decision-preview-open) > summary").click()
    page.locator("#decision-preview-open").click()
    dialog = page.get_by_role("dialog", name="決定表の候補評価")
    status = dialog.locator(':scope > p[role=status]')
    expect(dialog.locator('tbody td button').first).to_be_visible(timeout=30000)
    stop = dialog.locator('[data-matrix-stop]')

    dialog.locator('[data-matrix-toggle]').check()
    # Before any matrix page returns: target count shown, nothing evaluated yet.
    expect(status).to_contain_text(f"対象 {TOTAL} 件 · 評価済み なし · 未評価 1–{TOTAL} · 評価中", timeout=30000)
    expect(stop).to_be_enabled()
    steps = [snapshot(page, dialog, status, "開始直後・最初の集計応答前", log)]
    wait_held(page, held, 0)
    release(held, 0)

    # First page evaluated: evaluated and unevaluated ranges are distinct.
    expect(status).to_contain_text(f"評価済み 1–100 · 未評価 101–{TOTAL} · 評価中", timeout=30000)
    steps.append(snapshot(page, dialog, status, "1ページ目を評価後", log))
    wait_held(page, held, 100)

    stop.click()
    # Stop applies at once, even though the second page has not answered.
    expect(status).to_contain_text("中断（残りは未評価。PASS・仕様欠落ではありません）", timeout=30000)
    text = status.inner_text()
    assert f"評価済み 1–100 · 未評価 101–{TOTAL}" in text, text
    assert "評価完了" not in text and "評価中" not in text, text
    expect(stop).to_be_disabled()
    assert "部分集計" in text, text
    cells = dialog.locator('tbody td button')
    assert cells.count() >= 1, "rows fetched before the stop must stay visible"
    before = dialog.locator('tbody').inner_text()
    steps.append(snapshot(page, dialog, status, "停止直後（2ページ目は未応答）", log))
    dialog.screenshot(path=str(EVIDENCE / "decision-matrix-real-stop-stopped.png"))

    # The late response arrives after the stop and must not change anything.
    release(held, 100)
    page.wait_for_timeout(500)
    assert status.inner_text() == text
    assert dialog.locator('tbody').inner_text() == before
    assert log == [0, 100], log
    steps.append(snapshot(page, dialog, status, "遅延応答の後", log))
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "decision-matrix-real-stop-probe.json").write_text(json.dumps({
        "issue": 111,
        "commit": subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True,
                                 text=True, check=True).stdout.strip(),
        "platform": platform.platform(), "python": platform.python_version(),
        "result": "pass", "independentReview": "pending",
        "fixture": "examples/sync_fifo + 9 scenario partitions",
        "browser": f"msedge {browser.version}",
        "fixtureTotal": int(TOTAL),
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
            assert data["total"] == TOTAL, data["total"]
            assert data["next"] == ("100" if start == 0 else "200"), data["next"]
            item[1].fulfill(response=response)



if __name__ == "__main__":
    main()
