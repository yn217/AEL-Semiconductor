"""Isolated browser check for external overlay selection and stale responses."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript"}


def main():
    root = Path(__file__).resolve().parents[1]
    handler = partial(Handler, directory=str(root))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="msedge", headless=True)
                try:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    result = page.evaluate("""async () => {
                      const {setupExternalIntegration} = await import('/viewer/features/external-integration.mjs');
                      document.body.innerHTML = '<svg><g id="A"><rect x="10" y="20" width="30" height="20"/></g></svg>';
                      const root = document.querySelector('svg'), shape = root.querySelector('rect');
                      const geometry = shape.outerHTML;
                      let pending, context = {snapshotId:'S', profileId:'P'};
                      const ctl = setupExternalIntegration(root, {
                        byId: new Map([['A', root.querySelector('g')]]), getContext: () => context,
                        resolve: async msg => msg.correlationToken === 'late'
                          ? await new Promise(r => pending = r)
                          : {status:'resolved', autoReveal:true, candidates:['A']}
                      });
                      ctl.setFollow(true);
                      await ctl.receive({correlationToken:'one', cause:'user'});
                      const highlighted = root.querySelector('g').classList.contains('external-selection-highlight');
                      const duplicate = await ctl.receive({correlationToken:'one', cause:'user'});
                      const late = ctl.receive({correlationToken:'late', cause:'user'});
                      ctl.changed();
                      pending({status:'resolved', autoReveal:true, candidates:['A']});
                      const stale = await late;
                      ctl.setOnline(false);
                      const offline = await ctl.receive({correlationToken:'offline', cause:'user'});
                      ctl.dispose();
                      return {highlighted, duplicate:duplicate.status, stale:stale.status,
                              offline:offline.status, unchanged:shape.outerHTML === geometry};
                    }""")
                    assert result == dict(highlighted=True, duplicate="ignored", stale="stale",
                                          offline="offline", unchanged=True), result
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
