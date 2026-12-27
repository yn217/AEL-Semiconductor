"""Opt-in focused Edge smoke for the real versioned retest preview and local export."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import serve


def main():
    with TemporaryDirectory() as tmp:
        project = shutil.copytree(serve.PROJECT, Path(tmp) / "project",
                                  ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
        baseline = model_loader.load(project, full=True)
        obligation = project / ".sael/obligations/OB-002-01-02.json"
        record = json.loads(obligation.read_text(encoding="utf8"))
        record["condition"] += " · smoke revision"
        obligation.write_text(json.dumps(record, ensure_ascii=False), encoding="utf8")
        current = model_loader.load(project, full=True)
        assert baseline.snapshot_id != current.snapshot_id
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project, server.profile = project, None
            server.state = serve.State(server)
            server.state.publish(current)
            server.state.versions = (current, baseline)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel="msedge", headless=True)
                    try:
                        page = browser.new_page(accept_downloads=True)
                        errors, failed, requests, modules = [], [], [], []
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        def response(r):
                            path = urlsplit(r.url).path
                            if r.status >= 400:
                                failed.append((path, r.status))
                            if path.endswith("/impact-retest-draft.mjs"):
                                modules.append(r.status)
                        page.on("response", response)
                        page.on("request", lambda r: requests.append(parse_qs(urlsplit(r.url).query))
                                if urlsplit(r.url).path == "/api/v1/change-impact" else None)
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        page.locator("details:has(#diff-open) > summary").click()
                        page.locator("#diff-open").click()
                        dialog = page.locator("#source-diff-dialog")
                        dialog.locator("[data-retest]").click()
                        draft = dialog.locator('section[aria-label="再検証計画のローカル下書き"]')
                        expect(draft).to_be_visible()
                        check = dialog.get_by_role("checkbox", name="OB-002-01-02 を計画候補に含める")
                        expect(check).to_be_checked()
                        check.uncheck()
                        draft.locator("[data-export]").click()
                        expect(draft.locator("[data-message]")).to_contain_text("除外理由")
                        dialog.get_by_label("OB-002-01-02 の除外理由").fill("再確認担当へ引継ぎ")
                        draft.locator("summary").click()
                        draft.locator('[data-field="seed"]').fill("42")
                        with page.expect_download() as downloaded:
                            draft.locator("[data-export]").click()
                        data = json.loads(Path(downloaded.value.path()).read_text(encoding="utf8"))
                        assert data["baselineSnapshotId"] == baseline.snapshot_id
                        assert data["snapshotId"] == current.snapshot_id
                        assert data["context"]["seed"] == "42"
                        assert any(r["obligationId"] == "OB-002-01-02" and
                                   r["exclusionReason"] == "再確認担当へ引継ぎ" for r in data["excluded"])
                        assert data["execution"] == "not_requested" and data["approval"] == "not_applied"
                        dialog.locator("[data-retest]").click()
                        expect(check).not_to_be_checked()
                        assert requests[-1]["baseline"] == [baseline.snapshot_id]
                        assert requests[-1]["snapshot"] == [current.snapshot_id]
                        assert modules == [200], modules
                        assert not errors and not failed, (errors, failed)
                        print("Impact retest browser smoke: PASS")
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join(timeout=5)


if __name__ == "__main__":
    main()
