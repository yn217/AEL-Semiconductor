"""Check FX-03/04 source inspection evidence in a disposable Workbench project."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server
from viewer_helpers import enable_follow, show_candidate

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.create_axi_arbiter_inspection_project import create_project


def main():
    with TemporaryDirectory() as folder:
        project = Path(folder) / 'axi'
        result = create_project(ROOT / 'examples/axi_write_arbiter', project)
        assert result['state'] == 'current'
        with local_server(project) as url, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge', headless=True)
            try:
                page = browser.new_page(viewport=dict(width=1600, height=900))
                page.goto(url)
                expect(page.locator('#jump option[value="REQ-AWA-002"]')).to_be_attached(timeout=30000)
                enable_follow(page)
                for req, pattern in (('REQ-AWA-002', 'VP-AWA-02'), ('REQ-AWA-004', 'VP-AWA-05')):
                    page.locator('#jump').select_option(req)
                    show_candidate(page)
                    expect(page.locator('#spec mark').filter(has_text=req)).to_have_count(1)
                    expect(page.locator('#rtl mark').first).to_be_attached(timeout=15000)
                    page.locator('#right-kind').select_option('pattern')
                    page.locator(f'#verification .pattern-index button[data-id="{pattern}"]').click()
                    card = page.locator(f'#verification .pattern-card[data-id="{pattern}"]')
                    card.locator('[data-checkpoint-evidence]').first.click()
                    expect(card.locator('.checkpoint-evidence')).to_contain_text('判定不能')
                    expect(card.locator('.checkpoint-evidence')).to_contain_text('AWA-STRUCTURAL-01')
                    page.locator('#right-kind').select_option('sva')
                    show_candidate(page)
                    pick = page.locator('#verification').get_by_role('button', name='SVA / Checker ファイルを選択')
                    if pick.is_visible():
                        pick.click()
                        dialog = page.get_by_role('dialog', name='比較ファイルを開く')
                        dialog.get_by_role('searchbox').fill('axi_write_arbiter_sva.sv')
                        dialog.get_by_role('button', name='verif/axi_write_arbiter_sva.sv · sva').click()
                    expect(page.locator('#verification')).to_contain_text('module axi_write_arbiter_sva', timeout=15000)
            finally:
                browser.close()
    print('FX-03/04 AXI versioned source inspection: PASS')


if __name__ == '__main__':
    main()
