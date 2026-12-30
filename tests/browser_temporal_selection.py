"""Check shared timeline selection and scoped restoration in the workbench."""
from pathlib import Path
import os
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / "fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", "*.sqlite3"))
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1920, "height": 1080})
                page.add_init_script("""window.sharedSelection=null
                  window.addEventListener('sael:selection-context',e=>window.sharedSelection=e.detail)""")
                def timeline(route):
                    response = route.fetch()
                    actual = response.json()
                    from urllib.parse import urlparse, parse_qs
                    query = parse_qs(urlparse(route.request.url).query)
                    axis = query["axis"][0]
                    start, end = int(query["from"][0]), int(query["to"][0])
                    events = [dict(id="EV-1", transactionRef="TX-1", instanceRef="u0",
                                   domainRef="clk", eventKind="accept", origin="observed",
                                   localEdge=10, phase="sampled",
                                   absoluteTime=dict(tick=10, unit="ps", base="run-base"),
                                   links=dict(rtl="rtl/sync_fifo.sv", wave="missing.vcd"))]
                    route.fulfill(json=dict(snapshotId=actual["snapshotId"], profileId=actual["profileId"],
                        axis=axis, status="ok", range=[start, end], extent=[10, 20],
                        events=events if start <= 10 <= end else [], gaps=[], coverage=[],
                        unplaced=[], excluded=[], verdicts={}))
                page.route("**/api/transaction-timeline/**", timeline)
                page.goto(url)
                page.locator("#jump option").first.wait_for(state="attached", timeout=45000)
                page.locator("summary").get_by_text("ファイル", exact=True).click()
                page.get_by_role("button", name="Transactionタイムライン", exact=True).click()
                dialog = page.locator("#transaction-timeline")
                marker = dialog.locator('[data-event-id="EV-1"][data-item="marker"]')
                marker.click()
                selection = page.evaluate("window.sharedSelection.temporal")
                assert (selection["eventId"], selection["instanceId"], selection["domainId"],
                        selection["phase"], selection["absoluteTime"]["base"]) == (
                            "EV-1", "u0", "clk", "sampled", "run-base")
                expect(page.locator("#selection-context")).to_contain_text("EV-1")
                evidence = os.environ.get("SAEL_UI_EVIDENCE")
                if evidence:
                    out = Path(evidence)
                    out.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(out / "temporal-selection-dark.png"))
                dialog.locator("[data-close]").click()
                if evidence:
                    page.locator("summary").get_by_text("表示", exact=True).click()
                    page.locator("#theme").click()
                    page.locator("summary").get_by_text("ファイル", exact=True).click()
                    page.get_by_role("button", name="Transactionタイムライン", exact=True).click()
                    expect(dialog).to_have_attribute("data-tt-selected", "EV-1")
                    page.screenshot(path=str(out / "temporal-selection-light.png"))
                    dialog.locator("[data-close]").click()
                page.locator("summary").get_by_text("ファイル", exact=True).click()
                page.get_by_role("button", name="Transactionタイムライン", exact=True).click()
                expect(dialog).to_have_attribute("data-tt-selected", "EV-1")
                dialog.locator('[data-nav="rtl"]').click()
                page.get_by_role("button", name="タイムラインの選択へ戻る").click()
                expect(dialog).to_have_attribute("data-tt-selected", "EV-1")
                dialog.locator('[data-nav="wave"]').click()
                expect(dialog.locator("[data-tt-status]")).to_contain_text("波形を解決できません")
                dialog.locator("[data-tt-ruler]").click(position={"x": 20, "y": 5})
                assert page.evaluate("window.sharedSelection.temporal") is None
            finally:
                browser.close()


if __name__ == "__main__":
    main()
