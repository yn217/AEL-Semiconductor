"""Verify relationship inspector metadata and source navigation on the FIFO project."""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory
import shutil
from browser_compare_scroll import local_server

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        project = Path(folder) / "fifo"
        shutil.copytree(ROOT / "examples/sync_fifo", project,
                        ignore=shutil.ignore_patterns(".sael-cache", "*.sqlite3"))
        server_context = local_server(project)
        url = server_context.__enter__()
        browser = pw.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            page_errors = []
            console_errors = []
            page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
            page.on("requestfailed", lambda request: console_errors.append(request.url + ": " + str(request.failure)))
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            server_errors = []
            page.on("response", lambda response: server_errors.append(response.url) if response.status >= 500 else None)
            page.goto(url)
            try:
                page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state="attached", timeout=45000)
            except Exception:
                print("Startup errors", page_errors, console_errors[:8], page.locator("#notice").inner_text())
                raise
            page.locator("#jump").select_option("REQ-FIFO-002")
            # Exercise the overflow affordance independently of viewport size.
            page.evaluate("window.dispatchEvent(new CustomEvent('sael:trace-overflow',{detail:true}))")
            page.locator("#trace-list-toggle").click()
            expect(page.locator("#dock-links-tab")).to_be_focused()
            expect(page.locator("#trace-dock-body")).to_be_visible()
            expect(page.locator("[data-trace-count]")).to_contain_text("承認済み")
            roles = page.get_by_role('group', name='役割別件数と一覧')
            role = roles.get_by_role('button').first
            expect(role).to_be_visible()
            role.click()
            expect(roles.get_by_role('button', name='全役割に戻す', exact=False)).to_be_visible()
            if os.environ.get('SAEL_ROLE_EVIDENCE'):
                out = Path(os.environ['SAEL_ROLE_EVIDENCE']); out.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(out / 'dark.png'))
                page.locator('details').filter(has=page.locator('#theme')).last.evaluate('e => e.open = true')
                page.locator('#theme').click()
                page.screenshot(path=str(out / 'light.png'))
                page.locator('#theme').evaluate('e => e.click()')
            roles.get_by_role('button', name='全役割に戻す', exact=False).click()
            status = page.locator('.trace-status-links button:not(:disabled)').first
            status.click()
            expect(status).to_have_attribute('aria-pressed', 'true')
            status.click()
            expect(page.locator('[data-trace-filter]')).to_have_value('all')
            page.evaluate("window.dispatchEvent(new CustomEvent('sael:trace-overflow',{detail:false}))")
            expect(page.locator("#trace-list-toggle")).to_be_hidden()
            page.evaluate("window.lastSelection=null; window.addEventListener('sael:selection-context',e=>window.lastSelection=e.detail)")
            check = page.locator("#dock-links tbody input[type=checkbox]").first
            check.check()
            expect(page.locator(".trace-selection-tools [role=status]")).to_contain_text("選択 1 /")
            assert page.evaluate("window.lastSelection.related.length") == 1
            if os.environ.get("SAEL_UI_EVIDENCE"):
                out = Path(os.environ["SAEL_UI_EVIDENCE"])
                out.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(out / "multiselect-dark.png"))
                page.locator("details").filter(has=page.locator("#theme")).last.evaluate("e => e.open = true")
                page.locator("#theme").click()
                page.screenshot(path=str(out / "multiselect-light.png"))
                page.locator("#theme").evaluate("e => e.click()")
            check.uncheck()
            page.get_by_role("button", name="表示ページを追加").click()
            assert page.evaluate("window.lastSelection.related.length") >= 1
            page.get_by_role("button", name="選択解除").click()
            assert page.evaluate("window.lastSelection.related.length") == 0
            page.locator("#dock-links tbody button").first.click()
            detail = page.locator("[data-trace-detail]")
            expect(detail).to_contain_text("implemented_by")
            expect(detail).to_contain_text("REQ-FIFO-002")
            expect(detail.get_by_role("button", name="specs/fifo.md", exact=False).first).to_be_visible()
            target = detail.get_by_role("button", name="対応範囲 ·", exact=False)
            expect(target).to_contain_text("rtl/sync_fifo.sv")
            target.click()
            expect(page.locator("#rtl mark").first).to_be_visible()
            expect(page.locator("#jump")).to_have_value("REQ-FIFO-002")
            detail.get_by_role("button", name="specs/fifo.md", exact=False).first.click()
            check.check()
            page.locator('#spec [data-source-line="35"]').scroll_into_view_if_needed()
            if page.locator("#workspace").evaluate("el => el.classList.contains('stacked')"):
                page.locator("#split-orientation").click()
            page.locator('#rtl [data-source-line="27"]').scroll_into_view_if_needed()
            page.wait_for_function("""() => [...document.querySelectorAll('.link-overlay path')]
              .some(p => p.getAttribute('d') && getComputedStyle(p).display !== 'none')""", timeout=10000)
            if os.environ.get("SAEL_UI_EVIDENCE"):
                out = Path(os.environ["SAEL_UI_EVIDENCE"])
                page.screenshot(path=str(out / "selected-trace-lines-dark.png"))
                page.locator("details").filter(has=page.locator("#theme")).last.evaluate("e => e.open = true")
                page.locator("#theme").click()
                page.screenshot(path=str(out / "selected-trace-lines-light.png"))
                page.locator("#theme").evaluate("e => e.click()")
            page.locator("#rtl").evaluate("el => el.scrollTop = 0")
            directions = page.locator(".trace-direction-controls")
            expect(directions).to_be_visible()
            directions.locator("summary").click()
            selected_row = directions.locator(".trace-direction-row").filter(has_text="選択中")
            expect(selected_row).to_be_visible()
            selected_row.get_by_role("button", name="選択中 · RTLの下の最寄り範囲へ移動", exact=False).click()
            assert not server_errors, server_errors
            assert not page_errors, page_errors
            if os.environ.get("SAEL_UI_EVIDENCE"):
                out = Path(os.environ["SAEL_UI_EVIDENCE"])
                out.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(out / "trace-inspector-dark.png"))
                page.locator("details").filter(has=page.locator("#theme")).last.evaluate("e => e.open = true")
                page.locator("#theme").click()
                page.screenshot(path=str(out / "trace-inspector-light.png"))
        finally:
            browser.close()
            server_context.__exit__(None, None, None)


if __name__ == "__main__":
    main()
