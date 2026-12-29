"""FX-07/08: inspect NoC requirements, RTL, SVA and patterns in the Workbench."""
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server
from viewer_helpers import enable_follow, show_candidate

ROOT = Path(__file__).resolve().parents[1]


def main():
    with local_server(ROOT / 'examples/noc_credit') as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport=dict(width=1600, height=900))
            page.goto(url)
            expect(page.locator('#jump option[value="REQ-NOC-002"]')).to_be_attached(timeout=30000)
            enable_follow(page)
            for req, pattern in (('REQ-NOC-002', 'VP-NOC-04'), ('REQ-NOC-005', 'VP-NOC-08')):
                page.locator('#jump').select_option(req)
                show_candidate(page)
                expect(page.locator('#spec mark').filter(has_text=req)).to_have_count(1)
                expect(page.locator('#rtl mark').first).to_be_attached(timeout=15000)
                page.locator('#right-kind').select_option('pattern')
                expect(page.locator('#verification')).to_contain_text(pattern, timeout=15000)
                page.locator(f'#verification .pattern-index button[data-id="{pattern}"]').click()
                card = page.locator(f'#verification .pattern-card[data-id="{pattern}"]')
                card.locator('[data-checkpoint-evidence]').first.click()
                expect(card.locator('.checkpoint-evidence')).to_contain_text('判定不能')
                expect(card.locator('.checkpoint-evidence')).to_contain_text('NOC-STRUCTURAL-01')
                page.locator('#right-kind').select_option('sva')
                show_candidate(page)
                pick = page.locator('#verification').get_by_role('button', name='SVA / Checker ファイルを選択')
                if pick.is_visible():
                    pick.click()
                    dialog = page.get_by_role('dialog', name='比較ファイルを開く')
                    dialog.get_by_role('searchbox').fill('noc_credit_sva.sv')
                    dialog.get_by_role('button', name='verif/noc_credit_sva.sv · sva').click()
                expect(page.locator('#verification')).to_contain_text('assert property', timeout=15000)
        finally:
            browser.close()
    print('FX-07/08 NoC Workbench navigation: PASS')


if __name__ == '__main__':
    main()
