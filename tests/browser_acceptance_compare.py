"""Focused browser checks for comparison acceptance IDs. Run one case at a time."""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from browser_compare_scroll import local_server


def click_command(page, selector):
    target = page.locator(selector).first
    if not target.is_visible():
        menu = target.locator("xpath=ancestor::details[1]")
        if menu.count() and not menu.evaluate("el => el.open"):
            menu.locator("summary").click()
    target.click()


def check_requirement(page):
    page.locator("#jump").select_option("REQ-FIFO-003")
    expect(page.locator("#status")).to_contain_text("REQ-FIFO-003")
    expect(page.locator("#spec .raw.selected").first).to_be_attached()
    expect(page.locator("#links button[data-id]").first).to_be_visible()
    page.locator("#links button[data-id]").first.click()
    expect(page.locator("#rtl mark").first).to_be_attached()
    check_exact_write_accept(page)


def check_spec_requirement_click(page):
    click_command(page, "#source")
    page.locator("#spec [data-id=REQ-FIFO-003]").click()
    expect(page.locator("#jump")).to_have_value("REQ-FIFO-003")
    expect(page.locator("#status")).to_contain_text("REQ-FIFO-003")
    page.locator('#links button[data-id="ANC-RTL-WR-ACCEPT"]').click()
    expect(page.locator("#rtl mark")).to_have_text(
        ["assign wr_accept = rst_n && wr_en && !full;"])
    expect(page.locator("#jump")).to_have_value("REQ-FIFO-003")


def check_exact_write_accept(page):
    page.locator("#jump").select_option("REQ-FIFO-003-A")
    page.locator("#links button[data-id='ANC-RTL-WR-ACCEPT']").click()
    # Independent literal from the reference RTL, not a resolver-derived span.
    expect(page.locator("#rtl mark")).to_have_text(
        ["assign wr_accept = rst_n && wr_en && !full;"])


def check_multiple_links(page):
    click_command(page, "#source")
    page.locator("#spec [data-id=REQ-FIFO-003]").click()
    links = page.locator("#links button[data-id]")
    expect(links).to_have_count(4)
    ids = links.evaluate_all("els => els.map(e => e.dataset.id)")
    assert len(set(ids)) == len(ids)
    expected = {
        "ANC-RTL-WR-ACCEPT": "assign wr_accept = rst_n && wr_en && !full;",
        "ANC-RTL-WR-GUARD": "end else if (wr_accept) begin",
        "ANC-RTL-WR-MEM": "mem[wr_ptr] <= wr_data;",
        "ANC-RTL-WR-PTR": "wr_ptr <= next_ptr(wr_ptr);",
    }
    assert set(ids) == set(expected), ids
    for link in ids:
        page.locator(f'#links button[data-id="{link}"]').click()
        expect(page.locator("#rtl mark").filter(has_text=expected[link])).to_have_text(expected[link])


def check_reverse_pointer(page):
    page.locator("#jump").select_option("REQ-FIFO-003-B")
    page.locator("#right-kind").select_option("rtl")
    row = page.locator('#rtl .mapped[data-line="38"]')
    expect(row).to_contain_text("wr_ptr <= next_ptr(wr_ptr);")
    row.focus()
    page.keyboard.press("Enter")
    # The pointer is referenced by three independent fixture traces.
    for requirement in ("REQ-FIFO-001", "REQ-FIFO-003-B", "REQ-FIFO-006"):
        expect(page.locator(f'#status [data-id="{requirement}"]')).to_be_visible()
    page.locator('#status [data-id="REQ-FIFO-006"]').click()
    expect(page.locator("#jump")).to_have_value("REQ-FIFO-006")
    expect(page.locator('#spec mark').first).to_be_attached()


def check_checkpoint(page):
    page.locator("#jump").select_option("REQ-FIFO-003-A")
    page.locator("#right-kind").select_option("pattern")
    page.locator('#verification [data-id="VP-FIFO-003-03"]').click()
    page.locator('#verification .pattern-card.active [data-checkpoint="CP-04"]').click()
    expect(page.locator('#verification [data-checkpoint="CP-04"][aria-pressed=true]')).to_have_count(1)
    # The comparison target changes independently of the specification pane.
    def specification_position():
        return page.locator('#spec').evaluate("""el => ({top: el.scrollTop, left: el.scrollLeft,
            selected: [...el.querySelectorAll('mark')].map(mark => mark.textContent)})""")
    before = specification_position()
    assert before['selected'], 'Expected a selected specification span'
    page.locator('#verification [data-observed-checkpoint="CP-04"] '
                 '[data-id="ANC-SVA-A-FULL-SIMULTANEOUS"]').click()
    expect(page.locator("#right-kind")).to_have_value("sva")
    expect(page.locator("#verification mark").first).to_be_attached()
    expect(page.locator("#verification mark").first).to_contain_text("a_full_simultaneous")
    expect(page.locator("#jump")).to_have_value("REQ-FIFO-003-A")
    assert specification_position() == before, 'SVA navigation moved the specification'
    page.locator('#right-kind').select_option('pattern')
    expect(page.locator('#verification [data-checkpoint="CP-04"][aria-pressed=true]')).to_have_count(1)
    assert specification_position() == before, 'Returning to the pattern moved the specification'


def check_missing_checkpoint(browser):
    source = Path(__file__).resolve().parents[1] / "examples/sync_fifo"
    with TemporaryDirectory() as tmp:
        project = Path(tmp) / "fifo"
        shutil.copytree(source, project)
        (project / ".sael/traces/TR-CP-003-03-CP-04.json").unlink()
        (project / ".sael/traces/TR-SB-FIFO-003-03-CP-04.json").unlink()
        with local_server(project) as url:
            page = browser.new_page()
            try:
                page.goto(url)
                page.locator('#jump option[value="REQ-FIFO-003-A"]').wait_for(state="attached")
                page.locator('#jump').select_option('REQ-FIFO-003-A')
                page.locator('#right-kind').select_option('pattern')
                page.locator('#verification [data-id="VP-FIFO-003-03"]').click()
                page.locator('#verification .pattern-card.active [data-checkpoint="CP-04"]').click()
                field = page.locator('#verification .pattern-card.active [data-observed-checkpoint="CP-04"]')
                expect(field).to_contain_text('観測リンクなし')
                expect(field.locator('[data-id]')).to_have_count(0)
            finally:
                page.close()


def scroll_to(pane, top):
    return pane.evaluate('(e, top) => {e.scrollTop = top; return e.scrollTop}', top)


def settle(page):
    page.evaluate('() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')


def mark_visible(page, pane_id):
    return page.evaluate("""(id) => {
      const pane = document.getElementById(id), mark = pane.querySelector('mark');
      if (!mark) return false;
      const p = pane.getBoundingClientRect(), r = mark.getBoundingClientRect();
      return r.top >= p.top && r.bottom <= p.bottom;
    }""", pane_id)


def check_follow(page):
    page.locator('#jump').select_option('REQ-FIFO-003-A')
    follow = page.locator('#follow')
    if follow.get_attribute('aria-pressed') == 'true':
        follow.click()
    expect(follow).to_have_attribute('aria-pressed', 'false')
    spec, rtl = page.locator('#spec'), page.locator('#rtl')
    positions = [pane.evaluate('e => {e.scrollTop=Math.min(120,e.scrollHeight-e.clientHeight); return e.scrollTop}')
                 for pane in (spec, rtl)]
    assert all(top > 0 for top in positions), positions
    # Follow OFF: scrolling either side must not move the other side, in both directions.
    scroll_to(rtl, 60)
    settle(page)
    assert spec.evaluate('e => e.scrollTop') == positions[0], 'RTL scroll moved the specification'
    scroll_to(spec, 30)
    settle(page)
    assert rtl.evaluate('e => e.scrollTop') == 60, 'specification scroll moved the RTL'
    positions = [spec.evaluate('e => e.scrollTop'), rtl.evaluate('e => e.scrollTop')]
    page.locator('#jump').select_option('REQ-FIFO-006')
    expect(page.locator('#status')).to_contain_text('REQ-FIFO-006')
    expect(page.locator('#spec mark').first).to_be_attached()
    settle(page)
    assert rtl.evaluate('e => e.scrollTop') == positions[1]
    # Selecting a requirement may move its own specification pane.
    positions = [spec.evaluate('e => e.scrollTop'), rtl.evaluate('e => e.scrollTop')]
    follow.click()
    expect(follow).to_have_attribute('aria-pressed', 'true')
    assert [spec.evaluate('e => e.scrollTop'), rtl.evaluate('e => e.scrollTop')] == positions
    # Follow ON without a new selection: a manual RTL scroll must not drag the specification.
    scroll_to(rtl, rtl.evaluate('e => e.scrollHeight - e.clientHeight'))
    settle(page)
    assert spec.evaluate('e => e.scrollTop') == positions[0], 'Follow ON scroll synchronized the specification'
    far_rtl = rtl.evaluate('e => e.scrollTop')
    page.locator('#jump').select_option('REQ-FIFO-003-A')
    page.locator('#links button[data-id="ANC-RTL-WR-ACCEPT"]').click()
    expect(page.locator('#rtl mark')).to_have_text(['assign wr_accept = rst_n && wr_en && !full;'])
    settle(page)
    assert rtl.evaluate('e => e.scrollTop') != far_rtl, 'next selection did not follow into the RTL'
    assert mark_visible(page, 'rtl'), 'followed RTL span is outside the visible pane'


def check_verification(page):
    page.locator("#jump").select_option("REQ-FIFO-003-A")
    page.locator("#right-kind").select_option("rtl")
    page.locator("#links button[data-id='ANC-RTL-WR-ACCEPT']").click()
    expect(page.locator("#rtl mark")).to_have_text(
        ["assign wr_accept = rst_n && wr_en && !full;"])
    expect(page.locator("#spec mark").first).to_be_attached()
    # Allow the selected source jump to finish before measuring user scroll.
    page.evaluate("""() => new Promise(resolve => {
      let stable=0, last=null;
      function tick() {
        const top=document.querySelector('#spec').scrollTop;
        stable=top===last?stable+1:0; last=top;
        if(stable>=5) resolve(); else requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    })""")
    spec = page.locator("#spec")
    scroll = spec.evaluate("e => {e.scrollTop=Math.min(160,e.scrollHeight-e.clientHeight); return e.scrollTop}")
    assert scroll > 0, "Specification fixture must scroll"
    page.locator("#right-kind").select_option("pattern")
    expect(page.locator("#verification [data-id=VP-FIFO-003-03]")).to_be_visible()
    assert page.locator("#jump").input_value() == "REQ-FIFO-003-A"
    assert spec.evaluate("e => e.scrollTop") == scroll
    page.locator("#verification [data-id=VP-FIFO-003-03]").click()
    expect(page.locator("#verification .pattern-card.active")).to_have_attribute(
        "data-id", "VP-FIFO-003-03")
    page.locator("#verification .pattern-card.active [data-checkpoint=CP-04]").click()
    page.locator('#verification [data-observed-checkpoint="CP-04"] [data-id^=ANC-SVA]').first.click()
    expect(page.locator("#right-kind")).to_have_value("sva")
    assert page.locator("#jump").input_value() == "REQ-FIFO-003-A"
    assert spec.evaluate("e => e.scrollTop") == scroll
    page.locator("#pattern-back").click()
    expect(page.locator("#right-kind")).to_have_value("pattern")
    expect(page.locator("#verification [data-checkpoint=CP-04][aria-pressed=true]")).to_have_count(1)
    assert page.locator("#jump").input_value() == "REQ-FIFO-003-A"
    assert spec.evaluate("e => e.scrollTop") == scroll
    page.locator("#right-kind").select_option("rtl")
    expect(page.locator("#rtl mark")).to_be_attached()
    page.locator("#right-kind").select_option("sva")
    expect(page.locator("#verification mark").first).to_contain_text("a_full_simultaneous")
    assert page.locator("#jump").input_value() == "REQ-FIFO-003-A"
    assert spec.evaluate("e => e.scrollTop") == scroll


CHECKS = {"AT-001": check_spec_requirement_click, "AT-002": check_reverse_pointer, "AT-003": check_multiple_links,
          "AT-004": check_verification, "AT-005": check_checkpoint, "AT-006": check_follow}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CHECKS, required=True)
    args = parser.parse_args()
    with local_server() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 860})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator('#jump option[value="REQ-FIFO-003"]').wait_for(state="attached")
            CHECKS[args.case](page)
            assert not errors, errors
            if args.case == "AT-005":
                check_missing_checkpoint(browser)
            print(f"{args.case}: focused browser check passed")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
