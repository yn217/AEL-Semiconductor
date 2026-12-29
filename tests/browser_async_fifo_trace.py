"""FX-01/02: real Workbench navigation for the two clock domains (Edge headless)."""
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from browser_compare_scroll import local_server
from viewer_helpers import enable_follow, show_candidate

ROOT = Path(__file__).resolve().parents[1]


def main():
    with local_server(ROOT / 'examples/async_fifo') as url, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport=dict(width=1600, height=900))
            page.goto(url)
            expect(page.locator('#spec .raw').first).to_be_attached(timeout=30000)
            enable_follow(page)
            for req, terms in (('REQ-AF-003', ('gray',)), ('REQ-AF-004', ('full', 'empty'))):
                page.locator('#jump').select_option(req)
                show_candidate(page)
                expect(page.locator('#rtl mark').first).to_be_attached(timeout=15000)
                expect(page.locator('#spec mark').filter(has_text=req)).to_have_count(1)
                text = page.locator('#rtl mark').all_text_contents()
                assert all(any(term in t.lower() for t in text) for term in terms), (req, text)
                page.locator('#right-kind').select_option('pattern')
                pattern_id = 'VP-AF-07' if req == 'REQ-AF-003' else 'VP-AF-01'
                page.locator(f'#verification .pattern-index button[data-id="{pattern_id}"]').click()
                card = page.locator(f'#verification .pattern-card[data-id="{pattern_id}"]')
                expect(card).to_be_visible()
                expect(card.locator('[data-checkpoint-evidence]').first).to_be_visible()
                card.locator('[data-checkpoint-evidence]').first.click()
                state = 'PASS' if req == 'REQ-AF-003' else '判定不能'
                expect(card.locator('.checkpoint-evidence')).to_contain_text(state)
                expect(card.locator('.checkpoint-evidence')).to_contain_text('AF-STRUCTURAL-01')
                if req == 'REQ-AF-003':
                    page.locator('#right-kind').select_option('sva')
                    expect(page.locator('#verification')).to_be_visible()
                    expect(page.locator('#verification')).not_to_be_empty(timeout=15000)
                    assert page.locator('#jump').input_value() == req
                page.locator('#right-kind').select_option('rtl')
                show_candidate(page)
        finally:
            browser.close()
    print('FX-01/02 async FIFO Workbench source navigation: PASS')


if __name__ == '__main__':
    main()
