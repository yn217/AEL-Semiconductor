"""Workbench regression for L2 trace navigation and versioned fixture results."""
import json
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evidence
import serve
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[1] / "tests"))
from unit.test_l2_mshr_fixture import L2MshrVersionedEvidence
from viewer_helpers import enable_follow, show_candidate


def main():
    fixture = L2MshrVersionedEvidence()
    fixture.setUp()
    try:
        for glob in ("specs/*.md", "rtl/*.sv", "verif/*.sv"):
            for source in fixture.root.glob(glob):
                source.write_bytes(source.read_bytes().replace(b"\r\n", b"\n"))
        fixture.digests = evidence.input_digests(fixture.load())
        fixture.place(fixture.run_record("PARTIAL", results=[dict(patternId=fixture.VP, checkpointId="CP-01",
                              artifactId="ART-LOG", reason="test fixture", status="pass")]))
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
                page.locator("#jump").select_option(fixture.REQ)
                expect(page.locator("footer small")).to_contain_text("未完了")
                enable_follow(page)
                show_candidate(page)
                expect(page.locator("#spec [data-source-line]").first).to_be_attached()
                expect(page.locator("#rtl [data-source-line]").first).to_be_attached()
                for filename in ("l2_mshr_req_ctrl.sv", "l2_mshr_table.sv"):
                    page.locator("#artifact-tabs").get_by_role("button", name="＋ ファイル").click()
                    dialog = page.get_by_role("dialog", name="比較ファイルを開く")
                    dialog.get_by_role("searchbox").fill(filename)
                    dialog.get_by_role("button", name=f"rtl/{filename} · rtl").click()
                    expect(page.locator("#right-file")).to_contain_text(filename)
                    expect(page.locator("#rtl [data-source-line]").first).to_be_attached()
                page.locator("#artifact-tabs").get_by_role("tab", name="追従表示").click()
                page.locator("#right-kind").select_option("evidence")
                expect(page.locator(".compare-evidence strong").first).to_contain_text("PASS")
                fixture.place(fixture.run_record("COMPLETE"))
                (fixture.root / ".sael/evidence/EV-PARTIAL.json").unlink()
                fixture.place(fixture.old("OLD", status="fail"))
                fixture.place(fixture.run_record("ALT", "fail", profileId="alt"))
                fixture.place(fixture.run_record("DEMO", "fail", provenance="synthetic"))
                server.state.refresh()
                page.reload()
                page.locator("#jump").select_option(fixture.REQ)
                expect(page.locator("footer small")).to_contain_text("合格")
                page.locator("#right-kind").select_option("evidence")
                page.locator("#verification").get_by_label("検証パタン", exact=True).select_option(fixture.VP)
                rows = page.locator(".compare-evidence .checkpoint-evidence-row")
                expect(rows.filter(has_text="run-COMPLETE")).to_contain_text("現行")
                expect(rows.filter(has_text="run-OLD")).to_contain_text("旧版")
                expect(rows.filter(has_text="run-DEMO")).to_contain_text("DEMO")
                expect(rows.filter(has_text="run-ALT")).to_have_count(0)
                assert page.locator("#jump").input_value() == fixture.REQ
                fixture.place(fixture.run_record("COMPLETE", status="fail"))
                server.state.refresh()
                page.reload()
                page.locator("#jump").select_option(fixture.REQ)
                expect(page.locator("footer small")).to_contain_text("失敗")
                (fixture.root / ".sael/evidence/EV-COMPLETE.json").unlink()
                server.state.refresh()
                page.reload()
                page.locator("#jump").select_option(fixture.REQ)
                expect(page.locator("footer small")).to_contain_text("版不一致")
            finally:
                browser.close()
                server.shutdown()
                thread.join()
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()
