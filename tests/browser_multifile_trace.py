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
        trace.update(id='TR-RTL-003-C-AUX', to={'id': 'ART-RTL-AUX'},
                     anchors=[dict(anchorId='ANC-RTL-AUX-PTR', role='implementation', order=0)])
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
                expect(links).to_have_count(3)
                ids = links.evaluate_all('els => els.map(e => e.dataset.id)')
                assert set(ids) == {'ANC-RTL-WR-GUARD', 'ANC-RTL-WR-MEM', 'ANC-RTL-AUX-PTR'}, ids
                labels = links.evaluate_all('els => els.map(e => e.textContent)')
                for index, label in enumerate(labels):
                    assert f'{index + 1}/3' in label and 'implementation' in label, label
                expected = {'ANC-RTL-WR-GUARD': 'end else if (wr_accept) begin',
                            'ANC-RTL-WR-MEM': 'mem[wr_ptr] <= wr_data;',
                            'ANC-RTL-AUX-PTR': 'wr_ptr <= next_ptr(wr_ptr);'}
                for anchor_id in ids:
                    page.locator(f'#links button[data-id="{anchor_id}"]').click()
                    expect(page.locator('#rtl mark').filter(has_text=expected[anchor_id]).first).to_be_visible()
                    if anchor_id == 'ANC-RTL-AUX-PTR':
                        expect(page.locator('#right-file')).to_contain_text('fifo_aux.sv')
                page.locator('#right-kind').select_option('sva')
                expect(page.locator('#jump')).to_have_value('REQ-FIFO-003-C')
            finally:
                browser.close()


if __name__ == '__main__':
    main()
