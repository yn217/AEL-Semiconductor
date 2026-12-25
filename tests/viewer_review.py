from viewer_helpers import enable_follow, show_candidate
"""Isolated browser smoke check for DEV-015 / REVUI-04 and REVUI-05."""
import shutil
import sys
import tempfile
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def inspect(page):
    page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state="attached")
    page.locator("#jump").select_option("REQ-FIFO-003-A")
    page.locator("#review-open").click()
    page.locator("#review-target").select_option("TR-RTL-003-A")
    expect(page.locator("#review-preview")).to_contain_text("wr_accept")


def confirm(page, action):
    submit = page.locator("#review-" + action)
    expect(submit).to_be_disabled()
    page.locator("#review-reason").fill("Full時の受付条件と書き込み要求を照合")
    expect(submit).to_be_disabled()
    page.locator("#review-confirm").check()
    with page.expect_response(lambda r: r.request.method == "POST") as event:
        submit.click()
    return event.value


def exercise(browser, server, folder):
    errors = []
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    ctx.set_default_timeout(18000)
    page, stale = ctx.new_page(), ctx.new_page()
    for tab in (page, stale):
        tab.on("pageerror", lambda exc: errors.append(str(exc)))
        tab.goto(f"http://127.0.0.1:{server.server_port}/")
        inspect(tab)
    assert not server.state.versions[0].by_kind["Review"]
    page.screenshot(path=folder / "sael-review-dark.png")
    accepted = confirm(page, "approve")
    assert accepted.status == 200, accepted.text()
    expect(page.locator("#review-status")).to_contain_text("保存しました")
    conflicting = confirm(stale, "reject")
    assert conflicting.status == 409, conflicting.text()
    expect(stale.locator("#review-status")).to_contain_text("409")
    expect(stale.locator("#review-reject")).to_be_disabled()
    expect(stale.locator("#review-status")).to_contain_text("承認済み", timeout=15000)
    assert len(server.state.versions[0].by_kind["Review"]) == 1
    stale.close()
    with page.expect_navigation():
        page.locator("#review-reload").click()
    inspect(page)
    expect(page.locator("#review-preview")).to_contain_text("承認済み")
    page.locator("#review-history summary").click()
    expect(page.locator("#review-history")).to_contain_text("受付条件")
    page.locator("#review-close").click()
    enable_follow(page)
    show_candidate(page)
    page.locator("#rtl mark").evaluate("""el=>{
      const range=document.createRange()
      range.selectNodeContents(el)
      const selection=window.getSelection()
      selection.removeAllRanges()
      selection.addRange(range)
    }""")
    page.locator("#review-open").click()
    expect(page.locator("#review-spans")).to_have_value("26:3-26:46")
    expect(page.locator("#review-preview")).to_contain_text("wr_accept")
    page.locator("#review-close").click()
    page.evaluate("window.getSelection().removeAllRanges()")
    if not page.locator("#theme").is_visible():
        page.locator("details").filter(has=page.locator("#theme")).locator("summary").first.click()
    page.locator("#theme").click()
    page.locator("#review-open").click()
    page.locator("#review-new").click()
    page.locator("#review-anchors").select_option("ANC-RTL-WR-GUARD")
    page.locator("#review-spans").fill("26:3-26:46")
    page.locator("#review-preview-button").click()
    expect(page.locator("#review-preview")).to_contain_text("新規アンカー 1 件")
    page.screenshot(path=folder / "sael-proposal-light.png")
    proposed = confirm(page, "save")
    assert proposed.status == 200, proposed.text()
    expect(page.locator("#review-status")).to_contain_text("保存しました")
    model = server.state.versions[0]
    key = proposed.json()["data"]["recordId"]
    assert key in model.valid_traces and key not in model.reviews
    record = model.records[key]
    assert record["lifecycle"] == "draft" and len(record["anchors"]) == 2
    assert all(item["anchorId"] in model.resolved for item in record["anchors"])
    assert not errors, errors
    ctx.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        project = shutil.copytree(serve.PROJECT, Path(tmp) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.project = project
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                exercise(browser, server, Path(tempfile.gettempdir()))
            finally:
                browser.close()
                server.shutdown()
