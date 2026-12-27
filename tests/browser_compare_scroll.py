"""Verify left-source position while switching right comparison artifacts."""
import argparse
from contextlib import contextmanager
from pathlib import Path
import sys
from threading import Thread
from playwright.sync_api import sync_playwright


@contextmanager
def local_server(project=None):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import serve
    with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
        server.project = project or serve.PROJECT
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}/'
        finally:
            server.shutdown()
            thread.join()


def check(url, channel):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, **({"channel": channel} if channel else {}))
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url, wait_until="domcontentloaded", timeout=120000)
            page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state="attached", timeout=30000)
            page.locator('#jump').select_option('REQ-FIFO-002')
            page.locator('#spec .row, #spec .raw').first.wait_for()
            # Wait for the linked source jump and its queued centering frames.
            page.locator('#spec mark').first.wait_for(timeout=30000)
            page.evaluate("""() => new Promise(resolve => {
              let frames=0, last=null;
              function tick(){
                const top=document.querySelector('#spec').scrollTop;
                frames=top===last?frames+1:0;last=top;
                if(frames>=30)resolve();else requestAnimationFrame(tick);
              } requestAnimationFrame(tick);
            })""")
            pane = page.locator('#spec')
            scroll = pane.evaluate("e => {e.scrollTop = Math.min(160, e.scrollHeight-e.clientHeight); return e.scrollTop}")
            assert scroll > 0, "Fixture must have a scrollable specification"
            # This fixture may have only proposed links. Follow mode then
            # correctly shows a missing-approved-link action instead of code.
            for kind, content in [('pattern', '#verification article'),
                                  ('sva', '#verification .row, #verification button:has-text("SVA / Checker ファイルを選択")'),
                                  ('rtl', '#rtl .row, #rtl button:has-text("RTL ファイルを選択")'),
                                  ('pattern', '#verification article')]:
                page.locator('#right-kind').select_option(kind)
                page.locator(content).first.wait_for(timeout=30000)
                assert page.locator('#jump').input_value() == 'REQ-FIFO-002'
                actual = pane.evaluate('e => e.scrollTop')
                assert actual == scroll, (kind, scroll, actual)
            assert not errors, errors
        finally:
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url')
    parser.add_argument('--channel', default='msedge')
    args = parser.parse_args()
    if args.url:
        check(args.url, args.channel)
    else:
        with local_server() as url:
            check(url, args.channel)
    print('Comparison scroll retention: PASS')
