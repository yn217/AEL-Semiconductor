"""Check pre/sample/post table cells against the API expectations and their source jumps."""
from pathlib import Path
from threading import Thread
import sys

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve

PHASES = ['input', 'pre', 'sample', 'post']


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
                try:
                    page = browser.new_page(viewport={"width": 1920, "height": 1080})
                    page.add_init_script("""window.jumps=[];
                      window.addEventListener('sael:source-jump',e=>window.jumps.push(e.detail))""")
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator('details:has(#interaction-preview-open) > summary').click()
                    page.locator('#interaction-preview-open').click()
                    dialog = page.get_by_role('dialog', name='動作組合せ候補')
                    dialog.locator('[data-left=READ][data-right=WRITE]').click(timeout=20000)
                    with page.expect_response(lambda r: 'interaction-preview' in r.url and 'case=' in r.url) as info:
                        dialog.locator('[data-cases] button').first.click()
                    data = info.value.json()
                    case = data['case']
                    expectations = [e for e in case['expectations'] if e['phase'] in PHASES]
                    assert expectations, 'case has no phase expectations'
                    phase_row = dialog.locator('.timing-grid thead tr').nth(1).locator('th')
                    expect(phase_row.first).to_be_attached()
                    headers = phase_row.all_inner_texts()
                    assert {'pre', 'sample', 'post'} <= set(headers), headers
                    step_ids = [s['id'] for s in sorted(case['steps'], key=lambda s: s['edge'])]
                    checked = 0
                    for e in expectations:
                        cell = dialog.locator('.timing-grid [data-expectation="' + e['id'] + '"]')
                        if cell.count() == 0:
                            continue
                        expect(cell.first).to_have_text(str(e['value']))
                        # Header phase for the cell's column must equal the recorded phase.
                        position = cell.first.evaluate("""el => {
                          const td=el.closest('td'), tr=td.parentElement;
                          const gaps=[...tr.children].slice(1,[...tr.children].indexOf(td))
                            .filter(c=>c.classList.contains('timing-gap')).length;
                          return [...tr.children].indexOf(td)-1-gaps}""")
                        assert position == step_ids.index(e['stepRef']) * 4 + PHASES.index(e['phase']), (e, position)
                        cell.first.click()
                        panel = dialog.locator('[data-detail]')
                        expect(panel).to_contain_text(e['observable'] + ' · ' + e['phase'] + ' · ' + str(e['value']))
                        for ref in e['sourceAnchorRefs']:
                            anchor = data['anchors'].get(ref)
                            if not anchor:
                                continue
                            page.evaluate("window.jumps.length=0")
                            panel.get_by_role('button', name=ref + ' · 原文へ').click()
                            jumps = page.evaluate("window.jumps")
                            assert len(jumps) == 1, jumps
                            assert jumps[0]['artifact'] == anchor['artifact'], (jumps, anchor)
                            assert jumps[0]['span'] == anchor['span'], (jumps, anchor)
                            checked += 1
                            break
                        if checked:
                            break
                    assert checked == 1, 'no expectation with resolvable source anchor'
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()
    print('Interaction phase table: PASS')


if __name__ == '__main__':
    main()
