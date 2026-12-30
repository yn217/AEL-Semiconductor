"""Verify windowed RTL keyboard lookup uses the complete selection."""
from pathlib import Path
import os
import sys
from threading import Thread
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = ROOT / "examples/sync_fifo"
        server.state = serve.State(server)
        with patch.object(serve, "EAGER_LIMIT", 0):
            server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                try:
                    page = browser.new_page(viewport={"width": 1600, "height": 1000})
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state="attached")
                    page.locator("#jump").select_option("REQ-FIFO-002")
                    row = page.locator("#rtl .mapped").first
                    row.wait_for()
                    with page.expect_response(lambda r: "/reverse-selection?" in r.url) as response:
                        row.focus()
                        page.keyboard.press("Enter")
                    reply = response.value
                    assert reply.status == 200, reply.status
                    query = parse_qs(urlsplit(reply.url).query)
                    assert int(query["last"][0]) == int(query["first"][0]) + 1
                    result = reply.json()
                    assert result["total"] >= len(result["items"])
                    assert len(result["items"]) == len(set(result["items"]))
                    page.locator("#jump").select_option("REQ-FIFO-002")
                    row = page.locator("#rtl .mapped").first
                    row.wait_for()
                    row.evaluate("""row => {
                      const walker=document.createTreeWalker(row,NodeFilter.SHOW_TEXT)
                      let node
                      while(node=walker.nextNode()){
                        if(node.parentElement.closest('.num')||!node.textContent.trim())continue
                        const range=document.createRange()
                        range.selectNodeContents(node)
                        const selection=window.getSelection()
                        selection.removeAllRanges();selection.addRange(range);return
                      }
                      throw Error('No source text')
                    }""")
                    page.get_by_role("button", name="選択範囲の関連").click()
                    dialog = page.get_by_role("dialog", name="選択範囲の関連")
                    attempts = []
                    def delay_index(route):
                        attempts.append(route.request.url)
                        if len(attempts) <= 2:
                            route.fulfill(status=(202 if len(attempts) == 1 else 429),
                                          content_type="application/json", body='{"state":"building"}')
                        else:
                            route.continue_()
                    page.route("**/reverse-selection?*", delay_index)
                    with page.expect_response(lambda r: "/reverse-selection?" in r.url and r.status == 200) as response:
                        dialog.get_by_text("選択範囲全体の関連要求").click()
                    assert response.value.status == 200
                    dialog.locator("details small").first.wait_for()
                    assert len(attempts) == 3, attempts
                    owner = dialog.locator("details div button").first
                    owner.wait_for()
                    owner_id = owner.inner_text()
                    dialog.get_by_role('button', name=owner_id+' の関連根拠').click()
                    details = page.get_by_role('dialog', name='選択範囲の関連根拠')
                    expect(details.get_by_role('status')).to_contain_text('件')
                    evidence = os.environ.get('SAEL_UI_EVIDENCE')
                    if evidence:
                        Path(evidence).mkdir(parents=True, exist_ok=True)
                        for light in (False, True):
                            page.evaluate("light => document.body.classList.toggle('light',light)", light)
                            page.screenshot(path=str(Path(evidence) / ('light.png' if light else 'dark.png')))
                    details.get_by_role('button', name='閉じる').click()
                    scroll = page.locator("#rtl").evaluate(
                        "e => {e.scrollTop=Math.min(120,e.scrollHeight-e.clientHeight); return e.scrollTop}")
                    assert scroll > 0
                    owner.click()
                    expect(page.locator("#jump")).to_have_value(owner_id)
                    expect(dialog).not_to_be_visible()
                    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                    assert page.locator("#rtl").evaluate("e => e.scrollTop") == scroll
                    page.locator("#jump").select_option("REQ-FIFO-002")
                    valid = page.locator("#rtl [data-hit]").filter(has_text="rd_valid <= rd_accept;").first
                    valid.wait_for(state="attached")
                    valid.evaluate("e => e.focus({preventScroll:true})")
                    scroll = page.locator("#rtl").evaluate(
                        "e => {e.scrollTop=Math.min(120,e.scrollHeight-e.clientHeight); return e.scrollTop}")
                    assert scroll > 0
                    page.keyboard.press("Enter")
                    # This fixture's link is indirect, so keyboard lookup must
                    # offer an explicit choice instead of auto-approving it.
                    choice = page.locator('#status button[data-id="REQ-FIFO-008"]')
                    expect(choice).to_be_visible()
                    choice.focus()
                    page.keyboard.press('Enter')
                    expect(page.locator("#jump")).to_have_value("REQ-FIFO-008")
                    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                    assert page.locator("#rtl").evaluate("e => e.scrollTop") == scroll
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
