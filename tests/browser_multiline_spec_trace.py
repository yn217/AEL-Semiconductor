"""PRD-004: exact multiline specification and RTL reverse navigation."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import serve


def main():
    with TemporaryDirectory() as directory:
        project = Path(directory) / 'fifo'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench'))
        path = project / '.sael/anchors/ANC-SPEC-002.json'
        anchor = json.loads(path.read_text(encoding='utf8'))
        lines = (project / 'specs/fifo.md').read_text(encoding='utf8').splitlines()
        span = anchor['snapshot']['span']
        end = span['endLine']
        span.update(startLine=end - 1, startColumn=1)
        expected = [lines[end - 2], lines[end - 1][:span['endColumn'] - 1]]
        anchor['locator']['textHash'] = hashlib.sha256('\n'.join(expected).encode('utf8')).hexdigest()
        path.write_text(json.dumps(anchor, ensure_ascii=False), encoding='utf8')

        for limit in (serve.EAGER_LIMIT, 0):
            with patch.object(serve, 'EAGER_LIMIT', limit), local_server(project) as url, sync_playwright() as pw:
                browser = pw.chromium.launch(channel='msedge', headless=True)
                try:
                    page = browser.new_page(viewport={'width': 1600, 'height': 900})
                    page.goto(url)
                    page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached')
                    page.locator('#jump').select_option('REQ-FIFO-002')
                    page.locator('#right-kind').select_option('rtl')
                    page.locator('#links button[data-id="ANC-RTL-RD-ACCEPT"]').click()
                    expect(page.locator('#rtl mark').filter(has_text='rd_accept').first).to_be_visible()

                    def check_spec():
                        for number, text in zip((end - 1, end), expected):
                            page.wait_for_function("""({number,text}) => {
                              const row=document.querySelector('#spec [data-source-line="'+number+'"]');
                              return row && [...row.querySelectorAll('mark')].map(m=>m.textContent).join('')===text;
                            }""", arg=dict(number=number, text=text))

                    check_spec()
                    page.locator('#rtl [data-hit]').filter(has_text='assign rd_accept').first.click()
                    owner = page.locator('#status button[data-id="REQ-FIFO-002"]')
                    expect(owner).to_be_visible()
                    owner.click()
                    expect(page.locator('#jump')).to_have_value('REQ-FIFO-002')
                    check_spec()
                finally:
                    browser.close()


if __name__ == '__main__':
    main()
