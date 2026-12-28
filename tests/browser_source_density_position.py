"""Changing density keeps the visible source position in the workbench."""
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
        server.project = ROOT / 'examples/sync_fifo'
        server.state = serve.State(server)
        server.state.refresh()
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page(viewport={'width': 1440, 'height': 900})
                    page.goto(f'http://127.0.0.1:{server.server_port}/')
                    page.locator('#spec .raw').first.wait_for(state='attached', timeout=60000)
                    result = page.evaluate("""() => {
                      const pane=document.querySelector('#spec'), rows=[...pane.querySelectorAll('[data-source-line]')]
                      if(rows.length<10)return {error:'too few source rows'}
                      pane.scrollTop=120
                      const top=()=>pane.getBoundingClientRect().top
                      const row=rows.find(n=>n.getBoundingClientRect().bottom>top()+1)
                      const before=row.getBoundingClientRect().top-top()
                      const select=document.querySelector('[aria-label="操作密度"]')
                      select.value='comfortable';select.dispatchEvent(new Event('change'))
                      return {before,after:row.getBoundingClientRect().top-top(),density:document.body.dataset.density}
                    }""")
                    assert result.get('density') == 'comfortable' and abs(result['before'] - result['after']) <= 2, result
                finally:
                    browser.close()
        finally:
            server.shutdown()


if __name__ == '__main__':
    main()
