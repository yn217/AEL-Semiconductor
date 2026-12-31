"""Exercise FIFO phase cells and source, RTL and evidence jumps in an isolated copy."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import hashlib
import json
import shutil
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve
import evidence
import model_loader
import reviews

PHASES = ['input', 'pre', 'sample', 'post']


def fixture(folder):
    project = Path(folder) / 'fifo'
    shutil.copytree(ROOT / 'examples/sync_fifo', project,
                    ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
    log = b'FIFO synthetic checkpoint fixture\n'
    (project / 'verif/phase-fixture.log').write_bytes(log)
    artifact = dict(schemaVersion=1, kind='Artifact', id='ART-PHASE-LOG', title='Phase fixture',
                    revision=1, lifecycle='draft', owner='fixture', artifactKind='log',
                    path='verif/phase-fixture.log', contentHash=hashlib.sha256(log).hexdigest(),
                    profiles=['default'])
    (project / '.sael/artifacts/ART-PHASE-LOG.json').write_text(json.dumps(artifact), encoding='utf8')
    for target in ('TR-RTL-007', 'TR-VP-007-01-007'):
        model = model_loader.load(project)
        reviews.write(project, model, '/api/v1/reviews', dict(
            expectedSnapshotId=model.snapshot_id, profileId=model.profile, targetId=target,
            targetDigest=model.target_digest(target), decision='approved', reason='Isolated browser fixture'))
    model = model_loader.load(project)
    run = dict(schemaVersion=1, kind='EvidenceRun', id='EV-PHASE', title='Synthetic phase fixture',
               revision=1, lifecycle='draft', owner='fixture', runId='phase-fixture', profileId=model.profile,
               tool=dict(name='fixture', version='1'), seed=1, startedAt='2026-01-01T00:00:00Z',
               endedAt='2026-01-01T00:01:00Z', provenance='synthetic', artifacts=['ART-PHASE-LOG'],
               inputs=dict(evidence.input_digests(model), commandDigest='0' * 64),
               results=[dict(patternId='VP-FIFO-007-01', checkpointId='CP-01', status='pass',
                             artifactId='ART-PHASE-LOG', reason='Synthetic fixture only',
                             span=dict(startLine=1, startColumn=1, endLine=1, endColumn=5))])
    manifest = Path(folder) / 'manifest.json'
    manifest.write_text(json.dumps(run), encoding='utf8')
    evidence.import_manifest(model, manifest, False)
    return project


def main():
    with TemporaryDirectory() as folder:
        project = fixture(folder)
        with serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler) as server:
            server.project = project
            server.state = serve.State(server)
            server.state.refresh()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(channel='msedge', headless=True)
                    try:
                        page = browser.new_page(viewport={'width': 1920, 'height': 1080})
                        page.add_init_script("""window.jumps=[];
                          window.addEventListener('sael:source-jump',e=>window.jumps.push(e.detail))""")
                        page.goto(f'http://127.0.0.1:{server.server_port}/')

                        def open_case():
                            dialog = page.get_by_role('dialog', name='動作組合せ候補')
                            if dialog.is_visible():
                                dialog.locator('[data-close]').first.click()
                            menu = page.locator('details:has(#interaction-preview-open)')
                            if not menu.evaluate('element => element.open'):
                                menu.locator(':scope > summary').click()
                            page.locator('#interaction-preview-open').click()
                            dialog.locator('[data-left=READ][data-right=WRITE]').click(timeout=30000)
                            with page.expect_response(lambda r: 'interaction-preview' in r.url and 'case=' in r.url) as info:
                                dialog.locator('[data-cases] button').first.click()
                            return dialog, info.value.json()

                        dialog, data = open_case()
                        case = data['case']
                        expectations = [e for e in case['expectations'] if e['id'] in ('E3', 'E1', 'E2')]
                        assert {e['phase'] for e in expectations} == {'pre', 'sample', 'post'}
                        for e in expectations:
                            cell = dialog.locator(f'.timing-grid [data-expectation="{e["id"]}"]')
                            expect(cell).to_have_count(1)
                            expect(cell).to_have_attribute('data-step-ref', e['stepRef'])
                            expect(cell).to_have_attribute('data-phase', e['phase'])
                            expect(cell).to_have_attribute('data-observable', e['observable'])
                            expect(cell).to_have_text(str(e['value']))
                            cell.click()
                            expect(dialog.locator('[data-detail]')).to_contain_text(
                                e['observable'] + ' · ' + e['phase'] + ' · ' + str(e['value']))
                        for selector in ('[data-cell="input"]', '[data-cell="operation"]'):
                            dialog, data = open_case()
                            dialog.locator('.timing-grid ' + selector).first.click()
                            panel = dialog.locator('[data-detail]')
                            expect(panel).to_contain_text('固有の仕様根拠が登録されていません')
                            expect(panel.get_by_role('button', name='原文へ移動')).to_have_count(0)
                        sources = [('.timing-grid [data-expectation="E1"]', '期待')]
                        first = True
                        for locator, kind in sources:
                            for target in ('spec', 'rtl', 'evidence'):
                                if not first:
                                    dialog, data = open_case()
                                first = False
                                dialog.locator(locator).first.click()
                                e = next(e for e in data['case']['expectations'] if e['id'] == 'E1')
                                panel = dialog.locator('[data-detail]')
                                ref = e['sourceAnchorRefs'][0]
                                if target == 'spec':
                                    details = panel.locator('details').filter(has_text=ref)
                                    details.locator('summary').click()
                                    button = details.get_by_role('button', name='原文へ移動')
                                    expected = data['anchors'][ref]
                                elif target == 'rtl':
                                    link = next(l for l in data['relatedLinks'][ref]['items'] if l['artifactKind'] == 'rtl')
                                    button = panel.get_by_role('button', name=link['requirementId'] + ' · rtl', exact=False).first
                                    expected = link
                                else:
                                    item = next(i for i in data['relatedEvidence'][ref] if i['runId'] == 'phase-fixture')
                                    button = panel.get_by_role('button', name='関連要求の証跡 · phase-fixture', exact=False)
                                    expected = item['jump']
                                page.evaluate('window.jumps.length=0')
                                button.click()
                                expect(dialog, f'{target} jump must close the dialog').to_be_hidden(timeout=5000)
                                jumps = page.evaluate('window.jumps')
                                assert len(jumps) == 1, jumps
                                assert (jumps[0]['artifact'], jumps[0]['span']) == (expected['artifact'], expected['span'])
                                if target == 'spec':
                                    expect(page.locator('#spec')).to_contain_text('full', timeout=15000)
                                elif target == 'rtl':
                                    expect(page.locator('#right-kind')).to_have_value('rtl')
                                    expect(page.locator('#rtl')).to_be_visible()
                                else:
                                    expect(page.locator('#right-kind')).to_have_value('log')
                                    expect(page.locator('#verification')).to_contain_text('FIFO synthetic', timeout=15000)
                        print('FIFO phase cells and spec/RTL/evidence jumps: PASS')
                    finally:
                        browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    main()
