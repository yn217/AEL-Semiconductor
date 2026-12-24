"""DEV-014 / AT-012, AT-026. Check the Workbench's approval-aware matrix."""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import coverage_report
import model_loader
import reviews
import serve


def prepare_project(folder):
    project = shutil.copytree(serve.PROJECT, folder / "fifo",
                              ignore=shutil.ignore_patterns(".sael-cache"))
    sidecar = project / ".sael"
    approved, pending = "OB-001-01-01", "OB-001-01-02"
    for path in (sidecar / "obligations").glob("*.json"):
        item = json.loads(path.read_text("utf8"))
        item["applicability"] = "NA" if item["id"] in (approved, pending) else "undecided"
        path.write_text(json.dumps(item), "utf8")
    unreviewed = model_loader.load(project)
    reviews.write(project, unreviewed, "/api/v1/reviews", {
        "profileId": unreviewed.profile, "expectedSnapshotId": unreviewed.snapshot_id,
        "targetId": approved, "targetDigest": unreviewed.target_digest(approved),
        "decision": "approved", "reason": "Isolated fixture for an approved applicability exclusion",
    })
    return project


def check_matrix(browser, project, windowed):
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = project
        server.state = serve.State(server)
        with patch.object(serve, "EAGER_LIMIT", 0 if windowed else serve.EAGER_LIMIT):
            model = server.state.publish(model_loader.load(project))
        assert bool(model.browse) is windowed
        unapproved_na = {item["entityId"] for item in model.diagnostics
                         if item["ruleId"] == "COV-001" and item["message"] == "Unapproved NA"}
        assert unapproved_na == {"OB-001-01-02"}
        base = f"http://127.0.0.1:{server.server_port}"
        path = f"/api/browse/{model.snapshot_id}/matrix-coverage"
        server_thread = Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        started, release = Event(), Event()
        build = coverage_report.summary

        def slow_report(snapshot):
            started.set()
            if not release.wait(15):
                raise TimeoutError("Matrix waited for the independent coverage report")
            return build(snapshot)

        context = browser.new_context(viewport={"width": 1920, "height": 1080})
        try:
            with patch.object(coverage_report, "summary", side_effect=slow_report) as summary:
                page = context.new_page()
                page.goto(base + "/")
                page.locator('details:has(#matrix-open) > summary').click(timeout=15000)
                expect(page.locator("#matrix-open")).to_be_visible(timeout=15000)
                page.locator("#matrix-open").click()
                dialog = page.locator("#matrix")
                coverage = dialog.locator(".mx-coverage")
                rows = dialog.locator("tbody tr")
                expect(rows.first).to_be_visible()
                assert started.wait(5)
                expect(coverage).to_contain_text("集計中")
                state = dialog.get_by_role("combobox", name="状態で絞り込み")
                state.select_option(label="対象外・承認済み")
                expect(rows).to_have_count(1)
                expect(rows.first).to_contain_text("OB-001-01-01")
                expect(rows.first).not_to_contain_text("証跡不足")
                state.select_option(label="対象外の申請")
                expect(rows).to_have_count(1)
                expect(rows.first).to_contain_text("OB-001-01-02")
                state.select_option(label="適用未決")
                expect(rows.first).to_be_visible()
                expect(rows.filter(has_text="OB-001-01-01")).to_have_count(0)
                state.select_option(index=0)
                expect(rows).to_have_count(32)
                matrix_requests = []
                page.on("request", lambda request: matrix_requests.append(request.url)
                        if "/matrix?" in request.url else None)
                search = dialog.get_by_role("searchbox")
                search.evaluate("""input => {
                  for (const value of ['OB-', 'OB-001-', 'OB-001-01-01']) {
                    input.value = value
                    input.dispatchEvent(new Event('input'))
                  }
                }""")
                expect(rows).to_have_count(1)
                expect(rows.first).to_contain_text("OB-001-01-01")
                if windowed:
                    assert len(matrix_requests) == 1, matrix_requests
                search.fill("")
                expect(rows).to_have_count(32)
                if windowed:
                    search_id = "a" * 32
                    cancel = page.request.post(base + "/api/v1/matrix/cancel",
                        headers={"Origin": base, "X-SAEL-Session": server.state.token,
                                 "X-SAEL-Confirm": "yes"},
                        data={"snapshotId": model.snapshot_id, "searchId": search_id})
                    assert cancel.ok
                    canceled = page.request.get(base + f"/api/browse/{model.snapshot_id}/matrix",
                        params={"term": "missing", "searchId": search_id})
                    assert canceled.status == 409
                    attempts = []

                    def busy_once(route):
                        attempts.append(route.request.url)
                        if len(attempts) == 1:
                            route.fulfill(status=429, body="busy")
                        else:
                            route.continue_()

                    page.route("**/matrix?*", busy_once)
                    search.fill("OB-001-01-01")
                    expect(rows).to_have_count(1)
                    assert len(attempts) == 2, attempts
                    page.unroute("**/matrix?*", busy_once)
                release.set()

                expect(coverage).to_contain_text("適用 0 · 対象外（承認済み） 1 · 未決 31")
                expect(coverage).to_contain_text("適用判断 1/32 (3.12%)")
                for label in ("計画充足", "実装リンク充足", "実行・評価完了", "現行合格"):
                    expect(coverage).to_contain_text(label + " 0/0 (分母なし)")
                response = page.request.get(base + path)
                assert response.ok and response.json()["summary"]["counts"]["na"] == 1
                assert page.request.get(base + path + "?invalid=1").status == 400
                retired = "/api/browse/" + "0" * 64 + "/matrix-coverage"
                assert page.request.get(base + retired).status == 409
                assert summary.call_count == 1

                evidence = os.environ.get("SAEL_UI_EVIDENCE")
                if evidence and not windowed:
                    output = Path(evidence)
                    output.mkdir(parents=True, exist_ok=True)
                    state.select_option(index=0)
                    expect(rows).to_have_count(32)
                    page.screenshot(path=str(output / "matrix-coverage-dark.png"))
                    dialog.get_by_role("button", name="閉じる").click()
                    page.locator('details:has(#theme) > summary').click()
                    page.locator("#theme").click()
                    page.locator('details:has(#matrix-open) > summary').click()
                    page.locator("#matrix-open").click()
                    page.screenshot(path=str(output / "matrix-coverage-light.png"))
        finally:
            release.set()
            context.close()
            server.shutdown()
            server_thread.join()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        project = prepare_project(Path(folder))
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            for windowed in (False, True):
                check_matrix(browser, project, windowed)
        finally:
            browser.close()
