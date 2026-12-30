"""C08 / AT-007: stale relation pages cannot replace the latest selection."""
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from unittest.mock import patch

from playwright.sync_api import Error, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
from sael.server import browse


def displayed_selection(page):
    return page.evaluate("""() => ({
      requirement: document.querySelector('#jump').value,
      comparison: document.querySelector('#right-kind').value,
      owner: document.querySelector('#links').dataset.owner,
      links: [...document.querySelectorAll('#links button[data-id]')].map(e => [e.dataset.id,e.textContent]),
      notice: document.querySelector('#notice').textContent,
      ranges: [...document.querySelectorAll('#spec [data-linked], #rtl [data-linked]')]
        .map(e => [e.dataset.sourceArtifact,e.dataset.sourceLine,e.dataset.sourceStart]),
      selection: [...document.querySelectorAll('#spec .selected, #rtl .selected, #links [aria-current=true]')]
        .map(e => [e.dataset.id,e.textContent])
    })""")


def main():
    with TemporaryDirectory() as directory:
        project = Path(directory) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        meta = project / '.sael'
        anchor = json.loads((meta / 'anchors/ANC-RTL-WR-GUARD.json').read_text(encoding='utf8'))
        trace_path = meta / 'traces/TR-RTL-003-C.json'
        trace = json.loads(trace_path.read_text(encoding='utf8'))
        for i in range(105):
            ident = f'ANC-RTL-RACE-{i:03}'
            (meta / 'anchors' / (ident + '.json')).write_text(
                json.dumps(dict(anchor, id=ident, title=ident)), encoding='utf8')
            trace['anchors'].append(dict(anchorId=ident, role='implementation', order=i + 2))
        trace_path.write_text(json.dumps(trace), encoding='utf8')
        with patch.object(serve, 'EAGER_LIMIT', 0), patch.object(browse, 'WINDOW', 1), \
             patch.object(browse, 'IMPLEMENTATION_REF_WINDOW_LIMIT', 10), \
             serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page(viewport={'width': 1440, 'height': 900})
                        errors = []
                        arrivals = []
                        releasing = False
                        page.on('pageerror', lambda error: errors.append(str(error)))
                        def observe(response):
                            if releasing and pattern.search(response.url):
                                arrivals.append(response.status)
                            elif response.status >= 400:
                                errors.append(f'{response.status} {response.url}')
                        page.on('response', observe)
                        page.goto(f'http://127.0.0.1:{server.server_port}/')
                        jump = page.locator('#jump')
                        try:
                            page.locator('#jump option[value="REQ-FIFO-003-C"]').wait_for(state='attached', timeout=4000)
                        except Error as error:
                            raise AssertionError(f'Workbench initialization failed: {errors}; notice: '
                                                 f'{page.locator("#notice").text_content()}') from error
                        jump.select_option('REQ-FIFO-003-C')
                        page.locator('#right-kind').select_option('rtl')
                        next_page = page.locator('#links [data-link-page="1"]')
                        expect(next_page).to_be_enabled(timeout=30000)
                        expect(page.locator('#links > small').first).to_contain_text('範囲 · 有効')
                        held = []
                        pattern = re.compile(r'/impact/[^/?]+\?start=100$')
                        def hold(route):
                            held.append((route, route.fetch()))
                        page.route(pattern, hold)
                        for index in range(3):
                            next_page.click()
                            deadline = monotonic() + 10
                            while len(held) < index + 1 and monotonic() < deadline:
                                page.wait_for_timeout(50)
                            assert len(held) == index + 1, 'Relationship page request not intercepted'
                        page.evaluate("""() => {
                          window.__changes=0
                          document.querySelector('#jump').addEventListener('change',()=>window.__changes++)
                        }""")
                        for i in range(100):
                            jump.select_option('REQ-FIFO-002' if i % 2 == 0 else 'REQ-FIFO-003-C')
                        expect(jump).to_have_value('REQ-FIFO-003-C')
                        expect(next_page).to_be_enabled(timeout=30000)
                        page.evaluate('() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
                        before = page.locator('#links .link-pages small').text_content()
                        selection = displayed_selection(page)
                        outcomes = []
                        releasing = True
                        for index, (route, response) in reversed(list(enumerate(held))):
                            try:
                                if index == 1:
                                    route.fulfill(status=503, body='obsolete response')
                                    outcomes.append('obsolete-503-fulfilled')
                                else:
                                    route.fulfill(response=response)
                                    outcomes.append('obsolete-200-fulfilled')
                            except Error as error:
                                if 'already handled' not in str(error) and 'aborted' not in str(error).lower():
                                    raise
                                outcomes.append('aborted')
                        page.evaluate('() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
                        assert page.evaluate('() => window.__changes') == 100
                        assert page.locator('#links .link-pages small').text_content() == before
                        assert before.startswith('1–100 / '), before
                        assert displayed_selection(page) == selection
                        assert not errors, errors
                        print(json.dumps(dict(selectionChanges=100, held=len(held), releaseOutcomes=outcomes,
                                              browserArrivals=arrivals)))
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join(timeout=5)


if __name__ == '__main__':
    main()
