"""NoC Workbench navigation and evidence freshness in an isolated project."""
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
from unit.test_noc_credit_fixture import NocCreditVersionedEvidence
from viewer_helpers import enable_follow, show_candidate


def main():
    fixture = NocCreditVersionedEvidence()
    fixture.setUp()
    try:
        req, patterns, _ = fixture.CASES["FX-07"]
        fixture.place(fixture.run_record(patterns[:1], "PARTIAL"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server, sync_playwright() as pw:
            server.project = fixture.root
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1600, "height": 900})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator("#jump").select_option(req)
                expect(page.locator("footer small")).to_contain_text("未完了")
                enable_follow(page)
                show_candidate(page)
                expect(page.locator("#spec [data-source-line]").first).to_be_attached()
                expect(page.locator("#rtl [data-source-line]").first).to_be_attached()
                page.locator("#artifact-tabs").get_by_role("tab", name="追従表示").click()
                page.locator("#right-kind").select_option("evidence")
                fixture.place(fixture.run_record(patterns, "COMPLETE"))
                (fixture.root / ".sael/evidence/EV-PARTIAL.json").unlink()
                fixture.place(fixture.run_record(patterns, "OLD", status="fail",
                              inputs=dict(fixture.digests, rtlDigest="f" * 64, commandDigest="0" * 64)))
                fixture.place(fixture.run_record(patterns, "ALT", status="fail", profileId="alt"))
                fixture.place(fixture.run_record(patterns, "DEMO", status="fail", provenance="synthetic"))
                server.state.refresh()
                page.reload()
                page.locator("#jump").select_option(req)
                expect(page.locator("footer small")).to_contain_text("合格")
                page.locator("#right-kind").select_option("evidence")
                page.locator("#verification").get_by_label("検証パタン", exact=True).select_option(patterns[0])
                rows = page.locator(".compare-evidence .checkpoint-evidence-row")
                expect(rows.filter(has_text="run-COMPLETE")).to_contain_text("現行")
                expect(rows.filter(has_text="run-OLD")).to_contain_text("旧版")
                expect(rows.filter(has_text="run-DEMO")).to_contain_text("DEMO")
                expect(rows.filter(has_text="run-ALT")).to_have_count(0)
                lock_req, lock_patterns, _ = fixture.CASES["FX-08"]
                fixture.place(fixture.run_record(lock_patterns, "LOCK"))
                server.state.refresh()
                page.reload()
                page.locator("#jump").select_option(lock_req)
                expect(page.locator("footer small")).to_contain_text("合格")
                page.locator("#right-kind").select_option("evidence")
                page.locator("#verification").get_by_label("検証パタン", exact=True).select_option(lock_patterns[0])
                expect(page.locator(".compare-evidence .checkpoint-evidence-row").filter(
                    has_text="run-LOCK")).to_contain_text("現行")
            finally:
                browser.close()
                server.shutdown()
                thread.join()
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()
