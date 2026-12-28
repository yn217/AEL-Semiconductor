"""Layout changes replace the current visit while target changes remain navigable."""
from pathlib import Path
import sys
from threading import Thread
from tempfile import TemporaryDirectory
import shutil
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def main():
    with TemporaryDirectory() as temp, serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project = shutil.copytree(Path(__file__).resolve().parents[1] / 'examples/sync_fifo',
                                        Path(temp) / 'fifo', ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        server.state = serve.State(server)
        server.state.refresh()
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                try:
                    page = browser.new_page(viewport={"width": 1600, "height": 900})
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state="attached")
                    page.locator('#jump').select_option('REQ-FIFO-002')
                    expect(page.locator('#jump')).to_have_value('REQ-FIFO-002')
                    length, key = page.evaluate('[history.length, history.state.saelView]')
                    page.locator('#swap').click()
                    page.locator('#split-orientation').click()
                    assert page.evaluate('[history.length, history.state.saelView]') == [length, key]
                    page.locator('#jump').select_option('REQ-FIFO-003')
                    expect(page.locator('#jump')).to_have_value('REQ-FIFO-003')
                    page.go_back()
                    expect(page.locator('#jump')).to_have_value('REQ-FIFO-002')
                    expect(page.locator('#split-orientation')).to_have_attribute('aria-pressed', 'true')
                    page.go_forward()
                    expect(page.locator('#jump')).to_have_value('REQ-FIFO-003')
                    page.evaluate("""() => {
                      const q=new URLSearchParams(location.hash.slice(1));
                      const key=['sael.last-work',q.get('project'),q.get('profile')].map(encodeURIComponent).join(':');
                      localStorage.setItem(key,'private');sessionStorage.setItem(key+'.tab','private');
                      sessionStorage.setItem('sael.source-reload','private');
                    }""")
                    page.route('**/api/v1/snapshots/current?*', lambda route: route.fulfill(status=401, body='{}'))
                    page.go_back()
                    expect(page.get_by_role('heading', name='アクセス権限が失効しました')).to_be_visible()
                    page.evaluate("window.dispatchEvent(new Event('pagehide'))")
                    assert page.evaluate("location.hash === '' && sessionStorage.getItem('sael.source-reload') === null")
                    assert page.evaluate("""() => !Object.keys(localStorage).some(k=>k.startsWith('sael.last-work:'))
                      && !Object.keys(sessionStorage).some(k=>k.startsWith('sael.last-work:'))""")
                    page.go_back()
                    expect(page.get_by_role('heading', name='アクセス権限が失効しました')).to_be_visible()
                finally:
                    browser.close()
        finally:
            server.shutdown()


if __name__ == '__main__':
    main()
