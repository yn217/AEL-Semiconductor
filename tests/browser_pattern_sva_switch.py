"""Switching between the pattern view and the SVA view keeps the requirement, pattern and checkpoint."""
from urllib.parse import parse_qs

from playwright.sync_api import expect

from browser_pattern_sections import fixture_server, sync_playwright


def hash_params(page):
    return {k: v[0] for k, v in parse_qs(page.url.split('#', 1)[1]).items()}


def assert_linked_range(page):
    linked = page.locator('#verification mark').first
    expect(linked).to_contain_text('a_full_simultaneous')
    in_view = page.evaluate("""() => {
      const pane = document.getElementById('verification'), mark = pane.querySelector('mark');
      const p = pane.getBoundingClientRect(), r = mark.getBoundingClientRect();
      return r.top >= p.top && r.bottom <= p.bottom;
    }""")
    assert in_view, 'linked SVA range is outside the visible pane'


def main():
    with fixture_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='msedge', headless=True)
        try:
            page = browser.new_page(viewport={'width': 2560, 'height': 1440})
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state='attached')
            page.locator('#jump').select_option('REQ-FIFO-003-A')
            page.locator('#right-kind').select_option('pattern')
            checkpoint = page.locator('#verification [data-checkpoint="CP-02"]').first
            checkpoint.click()
            assert checkpoint.get_attribute('aria-pressed') == 'true'
            before = hash_params(page)
            assert before['req'] == 'REQ-FIFO-003-A' and before['pattern'] == 'VP-FIFO-003-01'
            source_position = page.locator('#spec').evaluate("""el => {
              el.scrollTop = Math.floor((el.scrollHeight - el.clientHeight) / 2);
              return el.scrollTop;
            }""")
            assert source_position > 0, 'fixture must exercise a scrolled source pane'

            page.locator('#right-kind').select_option('sva')
            page.locator('#verification').get_by_text('承認済みの観測コードはありません').wait_for()
            sva = hash_params(page)
            assert sva['right'] == 'sva'
            for key in ('req', 'rev', 'pattern', 'follow'):
                assert sva[key] == before[key], key
            assert [k for k in before if k not in sva and k != 'right'] == [], 'selection keys dropped'
            assert page.locator('#verification [data-checkpoint]').count() == 0, 'unlinked SVA must stay missing'
            assert page.locator('#pattern-back').is_visible()
            assert abs(page.locator('#spec').evaluate('el => el.scrollTop') - source_position) <= 1

            page.locator('#right-kind').select_option('pattern')
            restored = page.locator('#verification [data-checkpoint="CP-02"]').first
            restored.wait_for()
            assert restored.get_attribute('aria-pressed') == 'true'
            assert page.locator('#jump').input_value() == 'REQ-FIFO-003-A'
            assert abs(page.locator('#spec').evaluate('el => el.scrollTop') - source_position) <= 1
            assert hash_params(page)['pattern'] == before['pattern']

            page.locator('#verification [data-id="VP-FIFO-003-03"]').click()
            page.locator('#verification .pattern-card.active [data-checkpoint="CP-04"]').click()
            page.locator('#verification [data-observed-checkpoint="CP-04"] '
                         '[data-id="ANC-SVA-A-FULL-SIMULTANEOUS"]').click()
            expect(page.locator('#right-kind')).to_have_value('sva')
            assert_linked_range(page)
            page.locator('#right-kind').select_option('pattern')
            page.locator('#verification [data-checkpoint="CP-04"][aria-pressed="true"]').wait_for()
            page.locator('#right-kind').select_option('sva')
            assert_linked_range(page)
            assert hash_params(page)['req'] == 'REQ-FIFO-003-A'
        finally:
            browser.close()
    print('Pattern/SVA switch retention: PASS')


if __name__ == '__main__':
    main()
