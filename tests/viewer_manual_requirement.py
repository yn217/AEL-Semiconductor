"""Isolated manual source-to-requirement draft workflow."""
from pathlib import Path
from threading import Thread
import hashlib
import os
import shutil
import sys
import tempfile
from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve

def main():
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        project = shutil.copytree(serve.PROJECT, Path(tmp) / "fixture",
                                  ignore=shutil.ignore_patterns(".sael-cache"))
        source = project / "specs/fifo.md"
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
            server.daemon_threads = True
            server.project = project
            Thread(target=server.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="msedge", headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.on("pageerror", lambda error: print("PAGE ERROR", ascii(str(error))[:300]))
                page.on("console", lambda message: print("CONSOLE ERROR", ascii(message.text)[:500])
                        if message.type == 'error' else None)
                page.on("response", lambda response: print("HTTP ERROR", response.status, response.url)
                        if response.status >= 400 else None)
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                try:
                    try:
                        page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached', timeout=20000)
                    except Exception:
                        page.reload()
                        page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached', timeout=30000)
                    page.locator("#jump").select_option("REQ-FIFO-002")
                except Exception:
                    print("BOOT", ascii(page.locator("#status").inner_text())[:300],
                          ascii(page.locator("#notice").inner_text())[:300],
                          page.request.get(f"http://127.0.0.1:{server.server_port}/api/status").text()[:500])
                    raise
                row = page.locator('#spec [data-source-line]').first
                try:
                    expect(row).to_be_attached()
                except AssertionError:
                    print("SPEC", ascii(page.locator("#spec").inner_html())[:500])
                    print("NOTICE", ascii(page.locator("#notice").inner_text())[:500])
                    raise
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    evidence = Path(os.environ["SAEL_UI_EVIDENCE"])
                    evidence.mkdir(parents=True, exist_ok=True)
                page.locator("#workspace details[data-command-menu] summary").first.click()
                row.evaluate("""row => {
                  const walker=document.createTreeWalker(row,NodeFilter.SHOW_TEXT);
                  let node;
                  while((node=walker.nextNode()))
                    if(!row.firstChild.contains(node)&&node.textContent.trim().length>3)break;
                  const range=document.createRange();
                  range.setStart(node,0);range.setEnd(node,3);
                  const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);
                }""")
                page.locator("#manual-requirement").click()
                dialog = page.locator("#manual-requirement-dialog")
                expect(dialog).to_be_visible()
                dialog.locator('[data-signal-picker] summary').click()
                dialog.locator('[data-rtl-file]').select_option('ART-RTL')
                dialog.locator('[data-rtl-module]').fill('sync_fifo')
                dialog.locator('[data-signal-prefix]').fill('rd_accept')
                dialog.locator('[data-find-signals]').click()
                signal = dialog.locator('[data-signal-results] button').first
                expect(signal).to_contain_text('rd_accept', timeout=30000)
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    page.screenshot(path=evidence / 'signal-picker-dark.png')
                    page.locator('#theme').evaluate('button => button.click()')
                    page.screenshot(path=evidence / 'signal-picker-light.png')
                    page.locator('#theme').evaluate('button => button.click()')
                signal.click()
                expect(dialog.locator('[name="condition"]')).to_have_value('rd_accept')
                dialog.locator('[data-signal-results] button').filter(has_text='組合せに追加').first.click()
                dialog.locator('[data-signal-prefix]').fill('rd_en')
                dialog.locator('[data-find-signals]').click()
                dialog.locator('[data-signal-results] button').filter(has_text='組合せに追加').first.click()
                expect(dialog.locator('[data-combination-status]')).to_contain_text('4 組合せ')
                if os.environ.get('SAEL_UI_EVIDENCE'):
                    page.screenshot(path=evidence / 'combinations-dark.png')
                    page.locator('#theme').evaluate('button => button.click()')
                    page.screenshot(path=evidence / 'combinations-light.png')
                    page.locator('#theme').evaluate('button => button.click()')
                dialog.locator('[data-combination-table] button').first.click()
                expect(dialog.locator('[name="condition"]')).to_have_value(__import__('re').compile('rd_en'))
                dialog.locator('[name="condition"]').fill('')
                dialog.locator('[data-signal-picker] summary').click()
                dialog.locator('[data-existing] summary').click()
                dialog.locator('[data-existing-query]').fill('REQ-FIFO-002')
                expect(dialog.locator('[data-existing-status]')).to_have_attribute('data-query','REQ-FIFO-002')
                expect(dialog.locator('[data-existing-select] option[value="REQ-FIFO-002"]')).to_be_attached()
                dialog.locator('[data-existing-select]').select_option('REQ-FIFO-002')
                expect(dialog.locator('[data-existing-comparison]')).to_contain_text('REQ-FIFO-002')
                dialog.locator('[data-revise-existing]').click()
                expect(dialog.locator('[data-revision-status]')).to_contain_text('REQ-FIFO-002')
                expect(dialog.locator('[name="id"]')).to_have_value('')
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    page.screenshot(path=evidence / 'revision-draft-dark.png')
                    page.locator('#theme').evaluate('button => button.click()')
                    page.screenshot(path=evidence / 'revision-draft-light.png')
                    page.locator('#theme').evaluate('button => button.click()')
                dialog.locator('[data-undo]').click()
                expect(dialog.locator('[data-revision-status]')).to_have_text('')
                dialog.locator('[data-existing] summary').click()
                dialog.locator('[data-existing-query]').fill('REQ-FIFO-002')
                expect(dialog.locator('[data-existing-status]')).to_have_attribute('data-query','REQ-FIFO-002')
                expect(dialog.locator('[data-existing-select] option[value="REQ-FIFO-002"]')).to_be_attached()
                dialog.locator('[data-existing-select]').select_option('REQ-FIFO-002')
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    page.screenshot(path=evidence / "requirement-compare-dark.png")
                    page.locator("#theme").evaluate("button => button.click()")
                    page.screenshot(path=evidence / "requirement-compare-light.png")
                    page.locator("#theme").evaluate("button => button.click()")
                dialog.locator('[data-existing] summary').click()
                dialog.locator('[name="id"]').fill('REQ-FIFO-002')
                expect(dialog.locator('[data-id-status]')).to_contain_text('存在します')
                dialog.locator('[data-compare-id]').click()
                expect(dialog.locator('[data-existing-comparison]')).to_contain_text('REQ-FIFO-002')
                dialog.locator('[data-existing] summary').click()
                dialog.locator('[name="id"]').fill("REQ-MANUAL-TEST")
                dialog.locator('[name="title"]').fill("Manual draft")
                dialog.locator('[name="title"]').press("Tab")
                dialog.locator("[data-undo]").click()
                expect(dialog.locator('[name="title"]')).to_have_value("")
                dialog.locator("[data-redo]").click()
                expect(dialog.locator('[name="title"]')).to_have_value("Manual draft")
                expect(dialog.locator('[data-recovery-status]')).to_contain_text("復元用草案を保存")
                dialog.locator('[name="condition"]').fill("default")
                dialog.locator('[data-timing-helper] summary').first.click()
                for key,value in {'origin':'read request','clock':'clk','delay':'2'}.items():
                    dialog.locator('[data-time-'+key+']').first.fill(value)
                dialog.locator('[data-time-phase]').first.select_option('post')
                dialog.locator('[data-time-preview]').first.click()
                expect(dialog.locator('[data-time-after]').first).to_contain_text('2 cycle')
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    page.screenshot(path=evidence / 'timing-draft-dark.png')
                    page.locator('#theme').evaluate('button => button.click()')
                    page.screenshot(path=evidence / 'timing-draft-light.png')
                    page.locator('#theme').evaluate('button => button.click()')
                dialog.locator('[data-time-apply]').first.click()
                expect(dialog.locator('[data-timing]').first).to_have_value(__import__('re').compile('clock=clk'))
                dialog.locator('[data-numeric-helper] summary').first.click()
                for key,value in {'signal':'count','width':'8','unit':'count','value':'256'}.items():
                    dialog.locator('[data-num-'+key+']').first.fill(value)
                dialog.locator('[data-num-preview]').first.click()
                expect(dialog.locator('[data-num-status]').first).to_contain_text('0..255')
                expect(dialog.locator('[data-num-comparison]').first).to_be_hidden()
                dialog.locator('[data-num-value]').first.fill('255')
                dialog.locator('[data-num-preview]').first.click()
                expect(dialog.locator('[data-num-after]').first).to_contain_text('count = 255')
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    page.screenshot(path=evidence / 'numeric-draft-dark.png')
                    page.locator('#theme').evaluate('button => button.click()')
                    page.screenshot(path=evidence / 'numeric-draft-light.png')
                    page.locator('#theme').evaluate('button => button.click()')
                dialog.locator('[data-num-apply]').first.click()
                expect(dialog.locator('[data-expected]').first).to_have_value(__import__('re').compile('count = 255'))
                dialog.locator('[data-condition]').first.fill('empty && rd_en')
                dialog.locator('[data-exception-helper] summary').first.click()
                dialog.locator('[data-ex-condition]').first.fill('empty')
                dialog.locator('[data-ex-effect]').first.fill('hold pointer')
                dialog.locator('[data-ex-priority]').first.fill('1')
                dialog.locator('[data-ex-preview]').first.click()
                expect(dialog.locator('[data-ex-status]').first).to_contain_text('重なる候補')
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    page.screenshot(path=evidence / 'exception-preview-dark.png')
                    page.locator('#theme').evaluate('button => button.click()')
                    page.screenshot(path=evidence / 'exception-preview-light.png')
                    page.locator('#theme').evaluate('button => button.click()')
                dialog.locator('[data-ex-apply]').first.click()
                expect(dialog.locator('[data-exceptions]').first).to_have_value(__import__('re').compile('hold pointer'))
                dialog.locator('[data-exceptions]').first.fill('')
                for key, value in {"condition":"full", "expected":"no write",
                                   "timing":"same cycle", "observables":"wr_accept"}.items():
                    dialog.locator(f"[data-{key}]").fill(value)
                dialog.locator('[name="reason"]').fill("原文確認")
                original = dialog.locator('[name="statement"]').input_value()
                dialog.locator('[data-statement-conversion] summary').click()
                dialog.locator('[data-build-statement]').click()
                expect(dialog.locator('[data-candidate-statement]')).to_contain_text('no write')
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    page.screenshot(path=evidence / "statement-conversion-dark.png")
                    page.locator("#theme").evaluate("button => button.click()")
                    page.screenshot(path=evidence / "statement-conversion-light.png")
                    page.locator("#theme").evaluate("button => button.click()")
                expect(dialog.locator('[name="statement"]')).to_have_value(original)
                dialog.locator('[data-apply-statement]').click()
                expect(dialog.locator('[name="statement"]')).to_have_value(__import__('re').compile('no write'))
                dialog.locator('[data-expected]').fill('changed')
                dialog.locator('[data-parse-statement]').click()
                expect(dialog.locator('[data-parsed-structure]')).to_contain_text('no write')
                dialog.locator('[data-apply-structure]').click()
                expect(dialog.locator('[data-expected]')).to_have_value('no write')
                dialog.locator('[data-undo]').click()
                expect(dialog.locator('[data-expected]')).to_have_value('changed')
                dialog.locator('[name="statement"]').fill(original)
                dialog.locator('[data-expected]').fill('no write')
                dialog.locator('[data-statement-conversion] summary').click()
                if '--keep-draft' in sys.argv:
                    dialog.locator('[data-close]').click()
                    dialog.locator('[data-keep]').click()
                    expect(dialog).not_to_be_visible()
                    for menu in page.locator('#manual-requirement').locator('xpath=ancestor::details').all():
                        if not menu.evaluate('e => e.open'):
                            menu.locator('summary').first.click()
                    row.evaluate("""row => {
                      const walker=document.createTreeWalker(row,NodeFilter.SHOW_TEXT);
                      let node;
                      while((node=walker.nextNode()))
                        if(!row.firstChild.contains(node)&&node.textContent.trim().length>3)break;
                      const range=document.createRange();
                      range.setStart(node,0);range.setEnd(node,3);
                      const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);
                    }""")
                    page.locator('#manual-requirement').click()
                    expect(dialog).to_be_visible()
                    dialog.locator('[data-restore]').click()
                    expect(dialog.locator('[name="title"]')).to_have_value('Manual draft')
                dialog.locator("[data-preview]").click()
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    page.screenshot(path=evidence / "manual-dialog.png")
                expect(dialog.locator("[data-save]")).to_be_disabled()
                dialog.locator("[data-confirm]").check()
                if '--lost-response' in sys.argv:
                    def lose_response(route):
                        response = route.fetch()
                        assert response.status == 200, response.text()
                        route.abort('failed')
                    page.route('**/api/v1/manual-requirements', lose_response)
                    dialog.locator('[data-save]').click()
                else:
                    with page.expect_response(lambda r: r.url.endswith("/api/v1/manual-requirements")) as event:
                        dialog.locator("[data-save]").click()
                    assert event.value.status == 200, event.value.text()
                expect(dialog.locator("[data-status]")).to_contain_text("保存しました")
                assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
                assert list((project / ".sael/requirements").rglob("REQ-MANUAL-TEST.json"))
                if os.environ.get("SAEL_UI_EVIDENCE"):
                    page.screenshot(path=evidence / 'saved-continuation-dark.png')
                    page.locator('#theme').evaluate('button => button.click()')
                    page.screenshot(path=evidence / 'saved-continuation-light.png')
                    page.locator('#theme').evaluate('button => button.click()')
                dialog.locator('[data-next-source]').click()
                expect(page.locator('#notice')).to_contain_text('原文の続きに移動しました', timeout=60000)
                assert page.evaluate("sessionStorage.getItem('sael:manual-requirement-continuation:v1')") is None
            finally:
                browser.close()
                server.shutdown()


if __name__ == "__main__":
    main()
