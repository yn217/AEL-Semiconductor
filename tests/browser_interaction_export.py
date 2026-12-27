"""Check streamed interaction export and cancellation using a local file handle stub."""
from pathlib import Path
from threading import Thread
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page()
                page.add_init_script("""(() => {
                  window.exports=[]; window.blockWrite=false;
                  window.showSaveFilePicker=async()=>({createWritable:async()=>{
                    const record={chunks:[],closed:false,aborted:false};window.exports.push(record);
                    return {write:async chunk=>{record.chunks.push(chunk);
                      if(window.blockWrite)await new Promise(resolve=>window.releaseWrite=resolve)},
                      close:async()=>{record.closed=true},abort:async()=>{record.aborted=true}}
                  }})
                })()""")
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator('details:has(#interaction-preview-open) > summary').click()
                page.locator('#interaction-preview-open').click()
                dialog = page.get_by_role('dialog', name='動作組合せ候補')
                expect(dialog.locator('[data-matrix] button').first).to_be_visible(timeout=20000)
                dialog.locator('[data-export-json]').click()
                expect(dialog.locator('p[role=status]:not([data-bundle-status])')).to_contain_text('件を出力しました')
                result = page.evaluate("JSON.parse(window.exports[0].chunks.join(''))")
                assert result['count'] == len(result['cases']) > 0 and not result['verified']
                page.evaluate('window.blockWrite=true')
                dialog.locator('[data-export-csv]').click()
                expect(dialog.locator('[data-export-cancel]')).to_be_visible()
                page.wait_for_function('() => typeof window.releaseWrite === "function"')
                dialog.locator('[data-export-cancel]').click()
                page.evaluate('window.releaseWrite()')
                expect(dialog.locator('p[role=status]:not([data-bundle-status])')).to_contain_text('中止')
                assert page.evaluate('window.exports[1].aborted && !window.exports[1].closed')
                browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
