"""Check the stale RTL notice against a reindexed FIFO project."""
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright, expect
from browser_compare_scroll import local_server


def main():
    with TemporaryDirectory() as temp:
        project = Path(temp) / 'fifo'
        shutil.copytree('examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache', '.sael-workbench', '*.sqlite3'))
        path = project / 'rtl/sync_fifo.sv'
        rtl = path.read_text(encoding='utf8')
        path.write_text(rtl.replace('rd_accept', 'renamed_accept').replace('rd_ptr', 'renamed_ptr'), encoding='utf8')
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1600, 'height': 900})
                page.goto(url)
                page.locator('#jump option[value="REQ-FIFO-002"]').wait_for(state='attached')
                page.locator('#jump').select_option('REQ-FIFO-002')
                page.locator('#right-kind').select_option('rtl')
                follow = page.locator('#follow')
                if follow.get_attribute('aria-pressed') != 'true':
                    follow.click()
                expect(page.locator('#independent-rtl-notice')).to_contain_text('RTL 関連アンカーの位置を解決できません')
                if os.environ.get('SAEL_ROLE_EVIDENCE'):
                    out = Path(os.environ['SAEL_ROLE_EVIDENCE']); out.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(out / 'dark.png'))
                    page.locator('#theme').evaluate('e => e.click()')
                    page.screenshot(path=str(out / 'light.png'))
            finally:
                browser.close()


if __name__ == '__main__':
    main()
