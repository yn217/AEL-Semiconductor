"""PRD-005: navigate every non-contiguous range across two RTL artifacts."""
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory() as directory:
        project = Path(directory) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        metadata = project / '.sael'

        def read(path):
            return json.loads(path.read_text(encoding='utf-8-sig'))

        def write(path, value):
            path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf8')

        source = (project / 'rtl/sync_fifo.sv').read_text(encoding='utf8') + '\n// second artifact\n'
        (project / 'rtl/fifo_aux.sv').write_text(source, encoding='utf8', newline='\n')
        digest = hashlib.sha256(source.encode('utf8')).hexdigest()
        artifact = read(metadata / 'artifacts/ART-RTL.json')
        artifact.update(id='ART-RTL-AUX', title='rtl/fifo_aux.sv', path='rtl/fifo_aux.sv', contentHash=digest)
        write(metadata / 'artifacts/ART-RTL-AUX.json', artifact)
        anchor = read(metadata / 'anchors/ANC-RTL-WR-PTR.json')
        anchor.update(id='ANC-RTL-AUX-PTR', artifact='ART-RTL-AUX')
        anchor['snapshot']['contentHash'] = digest
        write(metadata / 'anchors/ANC-RTL-AUX-PTR.json', anchor)
        trace = read(metadata / 'traces/TR-RTL-003-C.json')
        trace['anchors'][0]['role'] = 'state_update'
        trace['anchors'][1]['role'] = 'output'
        trace['anchors'].append(dict(anchorId='ANC-RTL-WR-ACCEPT', role='acceptance', order=2))
        trace['rationale'] = 'fixture: write control and memory update'
        write(metadata / 'traces/TR-RTL-003-C.json', trace)
        trace.update(id='TR-RTL-003-C-AUX', to={'id': 'ART-RTL-AUX'},
                     anchors=[dict(anchorId='ANC-RTL-AUX-PTR', role='prohibition', order=0)], rationale=' ')
        write(metadata / 'traces/TR-RTL-003-C-AUX.json', trace)

        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1440, 'height': 860})
                page.goto(url)
                page.locator('#jump option[value="REQ-FIFO-003-C"]').wait_for(state='attached')
                page.locator('#jump').select_option('REQ-FIFO-003-C')
                page.locator('#right-kind').select_option('rtl')
                links = page.locator('#links button[data-id]')
                expect(links).to_have_count(4)
                ids = links.evaluate_all('els => els.map(e => e.dataset.id)')
                roles = {'ANC-RTL-WR-GUARD': 'state_update', 'ANC-RTL-WR-MEM': 'output',
                         'ANC-RTL-WR-ACCEPT': 'acceptance', 'ANC-RTL-AUX-PTR': 'prohibition'}
                # Trace IDs sort the auxiliary trace first; anchor order is explicit within each trace.
                assert ids == ['ANC-RTL-AUX-PTR', 'ANC-RTL-WR-GUARD',
                               'ANC-RTL-WR-MEM', 'ANC-RTL-WR-ACCEPT'], ids
                labels = links.evaluate_all('els => els.map(e => e.textContent)')
                for index, label in enumerate(labels):
                    assert f'{index + 1}/4' in label and roles[ids[index]] in label, label
                expected = {'ANC-RTL-WR-GUARD': 'end else if (wr_accept) begin',
                            'ANC-RTL-WR-MEM': 'mem[wr_ptr] <= wr_data;',
                            'ANC-RTL-WR-ACCEPT': 'assign wr_accept = rst_n && wr_en && !full;',
                            'ANC-RTL-AUX-PTR': 'wr_ptr <= next_ptr(wr_ptr);'}
                for anchor_id in ids:
                    page.locator(f'#links button[data-id="{anchor_id}"]').click()
                    expect(page.locator('#rtl mark').filter(has_text=expected[anchor_id]).first).to_be_visible()
                    if anchor_id == 'ANC-RTL-AUX-PTR':
                        expect(page.locator('#right-file')).to_contain_text('fifo_aux.sv')
                    page.locator(f'button[data-link-reasons]').nth(ids.index(anchor_id)).click()
                    dialog = page.get_by_role('dialog', name='関連リンクの根拠')
                    expect(dialog.locator('article strong')).to_contain_text(roles[anchor_id])
                    expect(dialog.locator('article p')).to_have_text(
                        '理由は未登録です。' if anchor_id == 'ANC-RTL-AUX-PTR' else 'fixture: write control and memory update')
                    dialog.get_by_role('button', name='閉じる').click()
                # Switching the comparison kind must preserve the selected requirement
                # and allow the same auxiliary source range to be reopened.
                page.locator('#right-kind').select_option('sva')
                expect(page.locator('#jump')).to_have_value('REQ-FIFO-003-C')
                page.locator('#right-kind').select_option('rtl')
                page.locator('#links button[data-id="ANC-RTL-AUX-PTR"]').click()
                expect(page.locator('#right-file')).to_contain_text('fifo_aux.sv')
                expect(page.locator('#rtl mark').filter(has_text=expected['ANC-RTL-AUX-PTR']).first).to_be_visible()
            finally:
                browser.close()


if __name__ == '__main__':
    main()
