"""Verify approved RTL follows requirements in the RTL/pattern comparison."""
import os
import shutil
import sys
import tempfile
from unittest.mock import patch
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import reviews
import serve


def main():
    with tempfile.TemporaryDirectory() as temp:
        project = Path(temp) / 'fixture'
        shutil.copytree(ROOT / 'examples/sync_fifo', project,
                        ignore=shutil.ignore_patterns('.sael-cache'))
        # Approvals exist only in this isolated test project.
        for target in ('TR-RTL-002', 'TR-RTL-003-A'):
            model = model_loader.load(project)
            state = reviews.describe(model, model.records[target])
            reviews.write(project, model, '/api/v1/reviews', dict(
                profileId=model.profile, expectedSnapshotId=model.snapshot_id,
                targetId=target, targetDigest=state['targetDigest'],
                decision='approved', reason='Browser fixture approval'))
        with local_server(project) as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1920, 'height': 1080})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(url)
                jump = page.locator('#jump')
                expect(jump.locator('option[value="REQ-FIFO-002"]')).to_be_attached()
                jump.select_option('REQ-FIFO-002')
                page.locator('#compare-preset').select_option('rtl-pattern')
                expect(page.locator('#left-label')).to_have_text('01　関連 RTL')
                expect(page.locator('#spec mark').filter(has_text='rd_accept').first).to_be_attached()
                expect(page.locator('#spec mark').filter(has_text='rd_ptr').first).to_be_attached()
                expect(page.locator('#verification article').first).to_be_attached()
                if os.environ.get('SAEL_UI_EVIDENCE'):
                    output = Path(os.environ['SAEL_UI_EVIDENCE'])
                    output.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(output / 'linked-rtl-pattern-dark.png'))
                    menu = page.locator('details:has(#theme)')
                    menu.locator('summary').click()
                    page.locator('#theme').click()
                    if menu.evaluate('el => el.open'):
                        menu.locator('summary').click()
                    page.screenshot(path=str(output / 'linked-rtl-pattern-light.png'))
                jump.select_option('REQ-FIFO-003-A')
                expect(page.locator('#spec mark').filter(has_text='wr_accept').first).to_be_attached()
                expect(page.locator('#verification article').first).to_be_attached()
                follow = page.locator('#follow')
                follow.click()
                expect(follow).to_have_text('承認リンクを追従')
                jump.select_option('REQ-FIFO-002')
                expect(page.locator('#spec mark').filter(has_text='rd_accept')).to_have_count(0)
                follow.click()
                expect(follow).to_have_text('承認リンク追従 ON')
                expect(page.locator('#spec mark').filter(has_text='rd_accept')).to_have_count(0)
                jump.select_option('REQ-FIFO-003-A')
                expect(page.locator('#spec mark').filter(has_text='wr_accept').first).to_be_attached()
                jump.select_option('REQ-FIFO-001')
                expect(page.get_by_text('承認済みリンクなし', exact=True)).to_be_visible()
                page.locator('#compare-preset').select_option('spec-rtl')
                expect(page.locator('#spec .raw').first).to_be_attached()
                assert not errors, errors
            finally:
                browser.close()
        # Repeat the critical path using the paged transport used by large projects.
        with patch.object(serve, 'EAGER_LIMIT', 0), local_server(project) as url, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport={'width': 1920, 'height': 1080})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(url)
                jump = page.locator('#jump')
                expect(jump.locator('option[value="REQ-FIFO-002"]')).to_be_attached()
                jump.select_option('REQ-FIFO-002')
                page.locator('#compare-preset').select_option('rtl-pattern')
                expect(page.locator('#spec mark').filter(has_text='rd_accept').first).to_be_attached(timeout=15000)
                expect(page.locator('#spec mark').filter(has_text='rd_ptr').first).to_be_attached(timeout=15000)
                jump.select_option('REQ-FIFO-003-A')
                expect(page.locator('#spec mark').filter(has_text='wr_accept').first).to_be_attached(timeout=15000)
                jump.select_option('REQ-FIFO-001')
                expect(page.get_by_text('承認済みリンクなし', exact=True)).to_be_visible(timeout=15000)
                assert not errors, errors
            finally:
                browser.close()
    print('Linked RTL/pattern follow: PASS')


if __name__ == '__main__':
    main()
