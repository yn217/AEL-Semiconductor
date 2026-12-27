"""AT-019: search, matrix comparison and history retain workspace state."""
import sys
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import serve


def state(page):
    return {
        "requirement": page.locator("#jump").input_value(),
        "comparison": page.locator("#right-kind").input_value(),
        "profile": page.evaluate("new URLSearchParams(location.hash.slice(1)).get('profile')"),
        "specTab": page.locator("#spec-tabs button.on").all_text_contents(),
        "artifactTab": page.locator("#artifact-tabs button.on").all_text_contents(),
        "follow": page.locator("#follow").get_attribute("aria-pressed"),
    }


def main():
    with serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler) as server:
        server.project, server.profile = serve.PROJECT, "default"
        server.state = serve.State(server)
        server.state.refresh()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.set_default_timeout(10000)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator("#spec .raw").first.wait_for()
                page.keyboard.press("Control+p")
                dialog = page.locator("#quick-open")
                dialog.locator("input").fill("REQ-FIFO-002")
                dialog.locator("[data-results] button").first.click()
                expect(page.locator("#jump")).to_have_value("REQ-FIFO-002")
                page.locator("#spec-tabs").get_by_role("button", name="＋ ファイル").click()
                files = page.get_by_role("dialog", name="左ペインのファイルを開く")
                files.locator("input").fill("specs/fifo.md")
                files.get_by_role("button", name="specs/fifo.md · spec").click()
                expect(page.locator("#spec-tabs button.on")).to_contain_text("specs/fifo.md")
                page.wait_for_function("new URLSearchParams(location.hash.slice(1)).get('req')==='REQ-FIFO-002'")
                if not page.locator('#follow').is_visible():
                    page.locator('#work-overflow summary').click()
                if page.locator('#follow').get_attribute('aria-pressed') == 'true':
                    page.locator('#follow').click()
                expect(page.locator('#follow')).to_have_attribute('aria-pressed', 'false')
                page.locator('#spec').evaluate('(el) => { el.scrollTop = 80 }')
                spec_position = page.locator('#spec').evaluate('(el) => el.scrollTop')
                assert spec_position > 0, spec_position
                page.locator('#rtl').evaluate('(el) => { el.scrollTop = 120 }')
                position = page.locator('#rtl').evaluate('(el) => [el.scrollTop, el.scrollLeft]')
                assert position[0] > 0, position
                assert page.locator('#spec').evaluate('(el) => el.scrollTop') == spec_position
                page.locator('#follow').click()
                expect(page.locator('#follow')).to_have_attribute('aria-pressed', 'true')
                page.evaluate('() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
                assert page.locator('#rtl').evaluate('(el) => [el.scrollTop, el.scrollLeft]') == position
                page.go_back()
                expect(page.locator('#follow')).to_have_attribute('aria-pressed', 'false')
                page.go_forward()
                expect(page.locator('#follow')).to_have_attribute('aria-pressed', 'true')
                expect(page.locator('#pin')).to_be_visible()
                page.locator('#pin').click()
                expect(page.locator('#fixed')).not_to_be_empty()
                pinned_query = page.evaluate("new URLSearchParams(location.hash.slice(1)).get('pin')")
                assert pinned_query, pinned_query
                page.locator('#jump').select_option('REQ-FIFO-003')
                expect(page.locator('#fixed')).not_to_be_empty()
                page.go_back()
                expect(page.locator('#jump')).to_have_value('REQ-FIFO-002')
                page.wait_for_function("p => new URLSearchParams(location.hash.slice(1)).get('pin')===p", arg=pinned_query)
                expect(page.locator('#fixed')).not_to_be_empty()
                page.locator('#follow').click()
                expect(page.locator('#follow')).to_have_attribute('aria-pressed', 'false')
                expect(page.locator('#fixed')).to_be_empty()
                page.locator('#follow').click()
                expect(page.locator('#follow')).to_have_attribute('aria-pressed', 'true')
                before = state(page)
                assert before["profile"] == server.profile, before
                assert any("specs/fifo.md" in tab for tab in before["specTab"]), before
                page.locator("details").filter(has=page.locator("#evidence-commands")).locator("summary").click()
                page.locator("#matrix-open").click()
                matrix = page.locator("#matrix")
                matrix.locator("input[type=search]").fill("REQ-FIFO-003-A")
                matrix.locator("tbody tr").filter(has_text="REQ-FIFO-003-A").first.get_by_role(
                    "button", name="仕様とパタンを比較").click()
                expect(matrix).not_to_be_visible()
                expect(page.locator("#right-kind")).to_have_value("pattern")
                expect(page.locator("#jump")).to_have_value("REQ-FIFO-003-A")
                expect(page.locator("#verification .pattern-card.active")).to_have_count(1)
                page.wait_for_function("new URLSearchParams(location.hash.slice(1)).get('req')==='REQ-FIFO-003-A'")
                compared = state(page)
                assert compared["profile"] == before["profile"]
                page.locator("#back").click()
                expect(page.locator("#jump")).to_have_value(before["requirement"])
                expect(page.locator("#right-kind")).to_have_value(before["comparison"])
                page.wait_for_function("new URLSearchParams(location.hash.slice(1)).get('req')==='REQ-FIFO-002'")
                assert state(page) == before, (state(page), before)
                page.locator("#next").click()
                expect(page.locator("#jump")).to_have_value(compared["requirement"])
                expect(page.locator("#right-kind")).to_have_value(compared["comparison"])
                expect(page.locator("#verification .pattern-card.active")).to_have_count(1)
                resumed = state(page)
                page.reload()
                expect(page.locator('#jump')).to_have_value(resumed['requirement'])
                expect(page.locator('#right-kind')).to_have_value(resumed['comparison'])
                expect(page.locator('#verification .pattern-card.active')).to_have_count(1)
                assert state(page) == resumed, (state(page), resumed)
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.locator("#work-guide [data-resume]").click()
                page.wait_for_function("r => new URLSearchParams(location.hash.slice(1)).get('req')===r", arg=resumed["requirement"])
                expect(page.locator("#jump")).to_have_value(resumed["requirement"])
                expect(page.locator("#right-kind")).to_have_value(resumed["comparison"])
                expect(page.locator("#verification .pattern-card.active")).to_have_count(1)
                assert state(page) == resumed, (state(page), resumed)
                assert not errors, errors
                browser.close()
                print("AT-006 / AT-019: Follow, tabs, search → matrix → comparison → history")
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
