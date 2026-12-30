"""DT-AT-01/03/04: compare rendered FIFO candidate values with the spec oracle."""
import json
import os
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    oracle = json.loads((ROOT / 'tests/contracts/fifo-decision-oracle.json').read_text(encoding='utf8'))
    expected = {r['id']: r for r in oracle['rows']}
    seen, pages, symbolic = set(), 0, 0
    with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
        server.project = ROOT / 'examples/sync_fifo'
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page()
                    page.goto(f'http://127.0.0.1:{server.server_port}/')
                    page.locator('details:has(#decision-preview-open) > summary').click()
                    page.locator('#decision-preview-open').click()
                    dialog = page.get_by_role('dialog', name='決定表の候補評価')
                    rows = dialog.locator('tbody tr[data-case-id]')
                    expect(rows.first).to_be_visible(timeout=30000)
                    if destination := os.environ.get('SAEL_SCREENSHOT_DIR'):
                        folder = Path(destination)
                        folder.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(folder / 'decision-dark.png'))
                        page.keyboard.press('Escape')
                        theme = page.locator('#theme')
                        menu = page.locator('details.command-menu').filter(has=theme)
                        if not menu.evaluate('e => e.open'):
                            menu.locator('summary').click()
                        theme.click()
                        page.locator('details:has(#decision-preview-open) > summary').click()
                        page.locator('#decision-preview-open').click()
                        expect(rows.first).to_be_visible(timeout=30000)
                        page.screenshot(path=str(folder / 'decision-light.png'))
                    while True:
                        pages += 1
                        for row in rows.all():
                            axes = row.locator('td').all_text_contents()[2:6]
                            rst, occ, wr, rd = axes
                            key = f'FIFO-DT-{rst}-{occ}-{wr}-{rd}'
                            assert key in expected and key not in seen, key
                            seen.add(key)
                            for output, value in expected[key]['expected'].items():
                                cell = row.locator(f'button[data-output-id="{output}"]')
                                text = cell.inner_text()
                                if '式 [expression]: ' in text:
                                    expect(cell).to_have_attribute('data-expectation-kind', 'expression')
                                    expression = text.split('式 [expression]: ', 1)[1].strip()
                                    pre = expected[key]['input']['pre_occupancy']
                                    known = {'pre': pre, 'pre+1': pre + 1, 'pre-1': pre - 1}
                                    assert expression in known, (key, output, expression)
                                    assert known[expression] == value, (key, output, expression, value)
                                    symbolic += 1
                                else:
                                    expect(cell).to_have_attribute('data-expectation-kind', 'literal')
                                    expect(cell).to_have_attribute('data-value-type', 'integer')
                                    expect(cell).to_contain_text(f'integer: {value}')
                                # Unapproved rules remain candidates in the actual UI.
                                expect(cell).to_have_attribute('data-specification-state', 'needs_review')
                        next_page = dialog.locator('[data-next]')
                        if next_page.is_disabled():
                            break
                        old_id = rows.first.get_attribute('data-case-id')
                        next_page.click()
                        expect(rows.first).not_to_have_attribute('data-case-id', old_id)
                    assert seen == set(expected), (len(seen), len(expected))
                    evidence = dict(browser=f'msedge {browser.version}', rows=len(seen),
                                    outputsChecked=sum(len(r['expected']) for r in expected.values()),
                                    pages=pages, symbolicOutputs=symbolic, state='candidate',
                                    oracle='fifo-decision-oracle.json')
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()
    path = ROOT / 'evidence/browser/decision-fifo-oracle.json'
    path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
