"""OPC-AT-06/07, OPC-D08: inspect competing and missing values in a disposable project."""
import json
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from browser_interaction_phase_table import fixture, serve


def main(evidence=None):
    with TemporaryDirectory() as folder:
        project = fixture(folder)
        path = project / 'analysis/interaction-preview.json'
        trace = json.loads((project / '.sael/traces/TR-RTL-007.json').read_text(encoding='utf8'))
        trace.update(id='TR-SVA-007-FIXTURE', title='Synthetic SVA candidate', relation='verified_by', role='check')
        trace['to']['id'] = 'ART-SVA'
        trace['anchors'] = [dict(anchorId='ANC-SVA-A-FULL-REJECT', role='check', order=0)]
        (project / '.sael/traces/TR-SVA-007-FIXTURE.json').write_text(json.dumps(trace), encoding='utf8')
        document = json.loads(path.read_text(encoding='utf8'))
        case = document['cases'][0]
        case['expectations'] += [
            dict(id='E-CONFLICT', stepRef='S0', phase='sample', observable='wr_accept', value='1',
                 sourceAnchorRefs=['ANC-SPEC-007']),
            dict(id='E-MISSING', stepRef='S0', phase='sample', observable='unknown_signal', value=None,
                 sourceAnchorRefs=[])]
        path.write_text(json.dumps(document, ensure_ascii=False), encoding='utf8')
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project, server.profile = project, None
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page(viewport={'width': 1920, 'height': 1080})
                        page.add_init_script("window.jumps=[];window.addEventListener('sael:source-jump',e=>window.jumps.push(e.detail))")
                        page.goto(f'http://127.0.0.1:{server.server_port}/')

                        def open_case():
                            page.locator('details:has(#interaction-preview-open) > summary').click()
                            page.locator('#interaction-preview-open').click()
                            dialog = page.get_by_role('dialog', name='動作組合せ候補')
                            dialog.locator('[data-left=READ][data-right=WRITE]').click(timeout=30000)
                            with page.expect_response(lambda r: 'interaction-preview' in r.url and 'case=' in r.url) as response:
                                dialog.locator('[data-cases] button').first.click()
                            data = response.value.json()
                            assert data['case']['id'] == case['id']
                            return dialog, data

                        dialog, data = open_case()
                        conflict = dialog.locator('.timing-grid [data-expectation="E0"]')
                        expect(conflict).to_contain_text('競合')
                        conflict.click()
                        panel = dialog.locator('[data-detail]')
                        comparison = panel.locator('[data-expectation-comparison]')
                        expect(comparison).to_contain_text('優先順位や採用値は自動決定しません')
                        comparison.get_by_role('button', name='E-CONFLICT', exact=False).click()
                        expect(panel).to_contain_text('wr_accept · sample · 1')
                        if evidence:
                            evidence.mkdir(parents=True, exist_ok=True)
                            comparison.scroll_into_view_if_needed()
                            page.screenshot(path=str(evidence / 'dark.png'))
                        expect(panel).to_contain_text('検証パタンへ')
                        expect(panel).to_contain_text('REQ-FIFO-007 · rtl · 承認済み')
                        expect(panel).to_contain_text('REQ-FIFO-007 · sva · 候補')
                        dialog.locator('.timing-grid [data-expectation="E-MISSING"]').click()
                        expect(panel).to_contain_text('未定義候補')
                        expect(panel).to_contain_text('仕様根拠は未登録')
                        dialog.locator('.timing-grid [data-expectation="E-CONFLICT"]').click()
                        source = panel.locator('details[data-source-anchor="ANC-SPEC-007"]')
                        source.locator('summary').click()
                        source.get_by_role('button', name='原文へ移動').click()
                        assert page.evaluate('window.jumps.length') == 1
                        expect(page.locator('#spec')).to_contain_text('full', timeout=15000)
                        for kind, review in [('rtl', '承認済み'), ('sva', '候補')]:
                            dialog, data = open_case()
                            dialog.locator('.timing-grid [data-expectation="E-CONFLICT"]').click()
                            panel = dialog.locator('[data-detail]')
                            link = next(item for item in data['relatedLinks']['ANC-SPEC-007']['items']
                                        if item['artifactKind'] == kind)
                            page.evaluate('window.jumps.length=0')
                            panel.get_by_role('button', name='REQ-FIFO-007 · ' + kind + ' · ' + review,
                                              exact=False).first.click()
                            jump = page.evaluate('window.jumps[0]')
                            assert (jump['artifact'], jump['span']) == (link['artifact'], link['span'])
                            expect(page.locator('#right-kind')).to_have_value(kind)
                        dialog, data = open_case()
                        dialog.locator('.timing-grid [data-expectation="E-CONFLICT"]').click()
                        dialog.locator('[data-detail]').get_by_role('button', name='VP-FIFO-007-01', exact=False).first.click()
                        expect(page.locator('#right-kind')).to_have_value('pattern')
                        if evidence:
                            page.get_by_text('表示', exact=True).click()
                            page.locator('#theme').click()
                            dialog, _ = open_case()
                            dialog.locator('.timing-grid [data-expectation="E-CONFLICT"]').click()
                            dialog.locator('[data-expectation-comparison]').scroll_into_view_if_needed()
                            page.screenshot(path=str(evidence / 'light.png'))
                        print('PASS: missing, conflict, candidate comparison and source navigation')
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--evidence', type=Path)
    main(parser.parse_args().evidence)
