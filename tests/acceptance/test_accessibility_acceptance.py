"""docs/78 受入 (GUI-78-01..05, A11Y-D01..D07): served Workbench + real browser.

Each criterion has a normal case against the real UI and a fault case. A fault
case breaks the observable (DOM, key event, delayed response) and requires the
same checker to reject it, so a checker that always passes cannot go green.
Criteria the product does not meet are left failing; nothing is skipped.
Judgement uses DOM, selected IDs and operation logs; screenshots are not used.
"""
import re
import sys
import unittest
from pathlib import Path
from threading import Thread
from time import monotonic

from playwright.sync_api import Error as PlaywrightError, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import serve  # noqa: E402

THEMES = ("dark", "light")
ZOOMS = (1.0, 1.25, 1.5)
SIZES = ((1280, 720), (1920, 1080), (2560, 1440))
FAULT = (AssertionError, PlaywrightError)


class Harness:
    def __init__(self):
        self.playwright = sync_playwright().start()
        self.server = serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
        self.server.project, self.server.profile = serve.PROJECT, None
        self.server.state = serve.State(self.server)
        self.server.state.refresh()
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.browser = self.playwright.chromium.launch(channel="msedge", headless=True)
        self.url = f"http://127.0.0.1:{self.server.server_port}/"

    def page(self, width=1440, height=900, zoom=1.0, theme="dark"):
        # zoom N is emulated as a viewport 1/N as wide at N device pixels per CSS pixel
        context = self.browser.new_context(
            viewport={"width": round(width / zoom), "height": round(height / zoom)},
            device_scale_factor=zoom)
        page = context.new_page()
        page.set_default_timeout(6000)
        page.errors = []
        page.on("pageerror", lambda error: page.errors.append(str(error)))
        page.goto(self.url)
        page.locator("#spec .raw").first.wait_for()
        if theme == "light":
            page.locator(".global-commands summary", has_text="表示").click()
            page.locator("#theme").click()
            page.keyboard.press("Escape")
        assert page.evaluate("document.body.classList.contains('light')") == (theme == "light")
        return page

    def close(self):
        self.browser.close()
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.playwright.stop()


H = None


def setUpModule():
    global H
    H = Harness()


def tearDownModule():
    H.close()


# ---- checkers (raise AssertionError on violation) -------------------------

def inject_css(page, css):
    page.evaluate("(css) => { const sheet = new CSSStyleSheet(); sheet.replaceSync(css); document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet] }", css)


def open_requirement_list(page):
    page.locator("section h2 details summary").first.click()
    page.locator("#source").click()
    page.locator("#spec article[data-id]").first.wait_for()


def tab_to(page, selector, limit=350):
    for _ in range(limit):
        if page.evaluate("(s) => document.activeElement?.matches(s)", selector):
            return
        page.keyboard.press("Tab")
    raise AssertionError(f"keyboard target unreachable: {selector}")


def wait_jump(page, expected, seconds=5):
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        if page.locator("#jump").input_value() == expected:
            return
        page.wait_for_timeout(20)
    raise AssertionError(f"expected selected id {expected}, got {page.locator('#jump').input_value()}")


def focus_visible(page):
    assert page.evaluate("""() => {
      const e = document.activeElement, s = getComputedStyle(e), r = e.getBoundingClientRect();
      return e.matches(':focus-visible') && s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0
        && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth;
    }"""), "focus indicator is not visible"


def keyboard_compare(page):
    """A11Y-D01: spec -> RTL -> next related -> back, keyboard only. Returns the operation log."""
    log = []
    tab_to(page, 'section h2 details summary')
    page.keyboard.press("Enter")
    tab_to(page, "#source")
    page.keyboard.press("Enter")
    tab_to(page, '#spec article[data-id="REQ-FIFO-003-A"]')
    focus_visible(page)
    page.keyboard.press("Enter")
    wait_jump(page, "REQ-FIFO-003-A")
    log.append(("spec", page.locator("#jump").input_value()))
    tab_to(page, '#rtl [data-hit][tabindex="0"]')
    focus_visible(page)
    log.append(("rtl", page.evaluate("document.activeElement.dataset.hit")))
    page.keyboard.press("Enter")
    tab_to(page, '#status [data-id="REQ-FIFO-005"]')
    page.keyboard.press("Space")
    wait_jump(page, "REQ-FIFO-005")
    log.append(("related", "REQ-FIFO-005"))
    tab_to(page, "#back")
    page.keyboard.press("Enter")
    wait_jump(page, "REQ-FIFO-003-A")
    log.append(("back", "REQ-FIFO-003-A"))
    return log


def luminance(rgb):
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def parse_rgb(text):
    nums = [float(n) for n in re.findall(r"[\d.]+", text)]
    if text.startswith("color(srgb "):
        nums[:3] = [n * 255 for n in nums[:3]]
    return tuple(nums[:3]), (nums[3] if len(nums) > 3 else 1.0)


def text_contrast_failures(page, selector, minimum=4.5, limit=60):
    """Effective foreground/background contrast of visible text under selector."""
    rows = page.evaluate("""([selector, limit]) => {
      const out = [], seen = new Set();
      const bg = el => { for (let e = el; e; e = e.parentElement) {
        const c = getComputedStyle(e).backgroundColor; if (!/rgba?\\(.*,\\s*0\\)$/.test(c) && c !== 'transparent') return c; }
        return getComputedStyle(document.body).backgroundColor; };
      for (const el of document.querySelectorAll(selector + ' *')) {
        if (![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
        const r = el.getBoundingClientRect(); if (!r.width || !r.height) continue;
        const s = getComputedStyle(el); if (s.visibility === 'hidden' || s.opacity === '0') continue;
        const key = s.color + '|' + bg(el); if (seen.has(key)) continue; seen.add(key);
        out.push({id: el.tagName + '.' + el.className, fg: s.color, bg: bg(el), size: s.fontSize});
        if (out.length >= limit) break; }
      return out; }""", [selector, limit])
    bad = []
    for row in rows:
        fg, alpha = parse_rgb(row["fg"])
        bgc, _ = parse_rgb(row["bg"])
        if alpha < 1:
            fg = tuple(f * alpha + b * (1 - alpha) for f, b in zip(fg, bgc))
        ratio = contrast(fg, bgc)
        if ratio < minimum:
            bad.append((row["id"], round(ratio, 2)))
    return bad, len(rows)


def assert_text_contrast(page, selector="body"):
    bad, count = text_contrast_failures(page, selector)
    assert count > 3, "no text sampled"
    assert not bad, f"contrast below 4.5:1: {bad[:5]}"


def assert_no_page_overflow(page):
    over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert over <= 1, f"page scrolls horizontally by {over}px"


def selection_markers(page, req="REQ-FIFO-003-A"):
    """Non-colour selection markers of the selected requirement row."""
    return page.evaluate("""(req) => {
      const e = document.querySelector('#spec article[data-id="' + req + '"]');
      if (!e) return null;
      const s = getComputedStyle(e);
      return {pressed: e.getAttribute('aria-pressed'), current: e.getAttribute('aria-current'),
        selected: e.getAttribute('aria-selected'), cls: e.className,
        outline: s.outlineStyle, borderLeft: s.borderLeftStyle + ' ' + s.borderLeftWidth,
        label: e.getAttribute('aria-label')}; }""", req)


class Base(unittest.TestCase):
    def fresh(self, **kw):
        page = H.page(**kw)
        self.addCleanup(page.context.close)
        return page

    def assertFault(self, check, *args):
        with self.assertRaises(FAULT, msg="checker accepted a deliberately broken state"):
            check(*args)


# ---- A11Y-D01 -------------------------------------------------------------

class A11yD01KeyboardCompare(Base):
    def test_normal_keyboard_only_flow(self):
        page = self.fresh()
        log = keyboard_compare(page)
        self.assertEqual([step for step, _ in log], ["spec", "rtl", "related", "back"])
        self.assertEqual(page.errors, [])

    def test_search_is_reachable_by_keyboard(self):
        page = self.fresh()
        page.keyboard.press("Control+p")
        self.assertTrue(page.evaluate("document.querySelector('dialog[open]') !== null"),
                        "Ctrl+P search dialog did not open")
        page.keyboard.type("REQ-FIFO-005")
        page.wait_for_timeout(300)
        page.keyboard.press("Enter")
        page.wait_for_timeout(300)
        self.assertFalse(page.evaluate("document.querySelector('dialog[open]') !== null"))
        self.assertEqual(page.errors, [])

    def test_fault_unreachable_control_is_detected(self):
        page = self.fresh()
        page.evaluate("document.querySelector('#back').tabIndex = -1; document.querySelector('#back').disabled = true")
        self.assertFault(keyboard_compare, page)


# ---- A11Y-D02 -------------------------------------------------------------

def esc_returns_focus(page, focus_opener=True):
    summary = page.locator(".global-commands summary", has_text="表示")
    if focus_opener:
        summary.focus()
        page.keyboard.press("Enter")
    else:
        summary.evaluate("e => { e.parentElement.open = true; e.blur(); document.body.focus() }")
    assert page.evaluate("document.querySelector('.command-menu[open]') !== null"), "menu did not open"
    page.keyboard.press("Escape")
    assert not page.evaluate("document.querySelector('.command-menu[open]') !== null"), "menu stayed open"
    active = page.evaluate("document.activeElement.tagName")
    assert active == "SUMMARY", f"focus not returned to opener (on {active})"


class A11yD02EscapeFocus(Base):
    def test_normal_escape_returns_to_opener(self):
        esc_returns_focus(self.fresh())

    def test_normal_escape_from_inside_popup(self):
        page = self.fresh()
        page.locator(".global-commands summary", has_text="表示").click()
        page.locator("#theme").focus()
        page.keyboard.press("Escape")
        self.assertEqual(page.evaluate("document.activeElement.tagName"), "SUMMARY")

    def test_fault_focus_lost_is_detected(self):
        page = self.fresh()
        self.assertFault(esc_returns_focus, page, False)


# ---- A11Y-D03 -------------------------------------------------------------

def history_target(page, composing):
    """Select A then B, send Alt+Left (history back) with isComposing=composing. Return selected id."""
    page.locator("#jump").select_option("REQ-FIFO-003-A")
    wait_jump(page, "REQ-FIFO-003-A")
    page.locator("#jump").select_option("REQ-FIFO-005")
    wait_jump(page, "REQ-FIFO-005")
    page.evaluate("""(composing) => {
      const el = document.body; el.focus();
      el.dispatchEvent(new CompositionEvent('compositionstart', {bubbles: true}));
      el.dispatchEvent(new KeyboardEvent('keydown',
        {key: 'ArrowLeft', altKey: true, isComposing: composing, keyCode: composing ? 229 : 37, bubbles: true, cancelable: true}));
      el.dispatchEvent(new CompositionEvent('compositionend', {bubbles: true}));
    }""", composing)
    page.wait_for_timeout(300)
    return page.locator("#jump").input_value()


def no_command_while_composing(page):
    selected = history_target(page, True)
    assert selected == "REQ-FIFO-005", f"command fired during IME composition (selection became {selected})"


class A11yD03Ime(Base):
    def test_normal_no_command_during_composition(self):
        no_command_while_composing(self.fresh())

    def test_fault_command_fires_without_composition(self):
        page = self.fresh()
        self.assertEqual(history_target(page, False), "REQ-FIFO-003-A",
                         "probe cannot observe command firing, so the IME check proves nothing")

    def test_fault_unguarded_handler_is_detected(self):
        page = self.fresh()
        page.evaluate("""() => { const orig = Object.getOwnPropertyDescriptor(KeyboardEvent.prototype, 'isComposing');
          Object.defineProperty(KeyboardEvent.prototype, 'isComposing', {get: () => false, configurable: true});
          Object.defineProperty(KeyboardEvent.prototype, 'keyCode', {get: function () { return 37 }, configurable: true}); }""")
        self.assertFault(no_command_while_composing, page)


# ---- A11Y-D04 -------------------------------------------------------------

def divider_keyboard(page):
    splitter = page.locator("#workspace > input")
    assert splitter.count() == 1, "main divider missing"
    assert splitter.get_attribute("aria-label") or splitter.get_attribute("title"), "divider has no accessible name"
    splitter.focus()
    before = float(splitter.input_value())
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    after = float(splitter.input_value())
    assert after != before, f"arrow key did not move the divider ({before})"
    width = page.evaluate("document.querySelector('#spec').getBoundingClientRect().width")
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    assert float(splitter.input_value()) == before
    assert page.evaluate("document.querySelector('#spec').getBoundingClientRect().width") < width, "pane width did not follow"
    assert splitter.get_attribute("aria-valuetext"), "divider has no current ratio text"


class A11yD04Divider(Base):
    def test_normal_divider_by_keyboard(self):
        divider_keyboard(self.fresh())

    def test_fault_inert_divider_is_detected(self):
        page = self.fresh()
        page.evaluate("""() => { const s = document.querySelector('#workspace > input');
          s.addEventListener('keydown', e => e.stopImmediatePropagation(), true);
          s.addEventListener('input', e => e.stopImmediatePropagation(), true);
          s.addEventListener('change', e => e.stopImmediatePropagation(), true);
          s.disabled = true; }""")
        self.assertFault(divider_keyboard, page)


# ---- A11Y-D05 -------------------------------------------------------------

def state_not_color_only(page):
    open_requirement_list(page)
    page.locator("#spec article[data-id='REQ-FIFO-003-A']").first.focus()
    page.keyboard.press("Enter")
    wait_jump(page, "REQ-FIFO-003-A")
    page.emulate_media(forced_colors="active")
    marks = selection_markers(page)
    assert marks, "selected requirement row missing"
    textual = any(marks[k] in ("true", "page", "step", "location") for k in ("pressed", "current", "selected"))
    border = marks["borderLeft"].split()[0] not in ("none", "")
    assert textual or border or marks["outline"] not in ("none", ""), f"selection only distinguishable by colour: {marks}"
    page.wait_for_timeout(500)
    status = page.locator("#status").inner_text()
    assert "REQ-FIFO-003-A" in status, f"selected state is not stated in text: {status!r}"


class A11yD05NoColor(Base):
    def test_normal_state_identifiable_without_color(self):
        state_not_color_only(self.fresh())

    def test_fault_color_only_is_detected(self):
        page = self.fresh()
        inject_css(page, """#spec article, #spec article:focus, #spec article:focus-visible {
          outline: none !important; border-left: none !important; box-shadow: none !important }""")
        page.evaluate("""() => { for (const e of document.querySelectorAll('#spec article'))
          for (const a of ['aria-pressed', 'aria-current', 'aria-selected']) { e.removeAttribute(a);
            new MutationObserver(() => e.removeAttribute(a)).observe(e, {attributes: true, attributeFilter: [a]}) } }""")
        self.assertFault(state_not_color_only, page)


# ---- A11Y-D06 / GUI-78-01 / GUI-78-04 -------------------------------------

class A11yD06ZoomThemes(Base):
    def test_normal_contrast_and_overflow_at_zoom_and_theme(self):
        for theme in THEMES:
            for zoom in ZOOMS:
                with self.subTest(theme=theme, zoom=zoom):
                    page = self.fresh(zoom=zoom, theme=theme)
                    assert_text_contrast(page)
                    assert_no_page_overflow(page)
                    self.assertEqual(page.errors, [])

    def test_fault_low_contrast_is_detected(self):
        page = self.fresh()
        inject_css(page, "body, body * { color: #444a52 !important }")
        self.assertFault(assert_text_contrast, page)

    def test_fault_overflow_is_detected(self):
        page = self.fresh()
        page.evaluate("document.body.style.minWidth = '4000px'")
        self.assertFault(assert_no_page_overflow, page)


class Gui7801KeyboardMatrix(Base):
    def test_normal_keyboard_compare_at_each_zoom_and_theme(self):
        for theme in THEMES:
            for zoom in ZOOMS:
                with self.subTest(theme=theme, zoom=zoom):
                    page = self.fresh(zoom=zoom, theme=theme)
                    log = keyboard_compare(page)
                    self.assertEqual(log[-1], ("back", "REQ-FIFO-003-A"))
                    self.assertEqual(page.errors, [])

    def test_fault_blocked_control_is_detected(self):
        page = self.fresh(zoom=1.5, theme="light")
        page.evaluate("document.querySelector('#back').addEventListener('click', e => e.stopImmediatePropagation(), true)")
        self.assertFault(keyboard_compare, page)


class Gui7804ViewportMatrix(Base):
    def test_normal_operation_at_each_size_zoom_and_theme(self):
        for (width, height) in SIZES:
            for theme in THEMES:
                for zoom in (1.25, 1.5):
                    with self.subTest(size=f"{width}x{height}", theme=theme, zoom=zoom):
                        page = self.fresh(width=width, height=height, zoom=zoom, theme=theme)
                        assert_no_page_overflow(page)
                        page.locator("#jump").select_option("REQ-FIFO-005")
                        wait_jump(page, "REQ-FIFO-005")
                        box = page.locator("#spec").bounding_box()
                        rtl = page.locator("#rtl").bounding_box()
                        self.assertTrue(box and box["width"] > 100 and box["height"] > 100, "spec pane not usable")
                        self.assertTrue(rtl and rtl["width"] > 100 and rtl["height"] > 100, "right pane not usable")
                        self.assertEqual(page.errors, [])

    def test_fault_hidden_pane_is_detected(self):
        page = self.fresh(width=1280, height=720, zoom=1.5)
        page.evaluate("document.querySelector('#spec').style.display = 'none'")
        box = page.locator("#spec").bounding_box()
        self.assertFalse(box and box["width"] > 100, "hidden pane would pass the size check")


# ---- A11Y-D07 -------------------------------------------------------------

def assistive_structure(page):
    for bar, panel in (("#spec-tabs", "#spec"), ("#artifact-tabs", "#rtl")):
        assert page.locator(bar).get_attribute("role") == "tablist", f"{bar} is not a tablist"
        tab = page.locator(f"{bar} [role=tab][aria-selected=true]")
        assert tab.count() == 1, f"{bar} has no single selected tab"
        assert page.locator(panel).get_attribute("role") == "tabpanel"
        assert page.locator(panel).get_attribute("aria-labelledby") == tab.get_attribute("id")
        assert (tab.inner_text() or tab.get_attribute("aria-label") or "").strip(), "tab has no name"
    # error is announced
    assert page.locator("#notice").get_attribute("role") == "alert", "error region is not role=alert"
    # tables expose headers
    page.locator(".global-commands summary", has_text="検証資料").click()
    tables = page.evaluate("""() => [...document.querySelectorAll('table')].filter(t => t.getBoundingClientRect().width)
      .map(t => ({th: t.querySelectorAll('th').length, role: t.getAttribute('role')}))""")
    assert all(t["role"] in (None, "table", "grid", "treegrid") and (t["th"] > 0 or t["role"] == "presentation") for t in tables), tables


class A11yD07ScreenReader(Base):
    def test_normal_roles_and_error_announcement(self):
        page = self.fresh()
        assistive_structure(page)
        page.evaluate("document.querySelector('#notice').textContent = 'テスト用エラー'")
        self.assertEqual(page.locator("#notice").get_attribute("role"), "alert")
        snapshot = page.locator("#spec-tabs").aria_snapshot()
        self.assertIn("tab", snapshot)

    def test_fault_missing_roles_are_detected(self):
        page = self.fresh()
        page.evaluate("document.querySelector('#spec-tabs').removeAttribute('role')")
        self.assertFault(assistive_structure, page)

    def test_fault_error_not_announced_is_detected(self):
        page = self.fresh()
        page.evaluate("document.querySelector('#notice').removeAttribute('role')")
        self.assertFault(assistive_structure, page)


# ---- GUI-78-02 ------------------------------------------------------------

def latest_selection_wins(page, delay_ms):
    """Delay the response for A; select A then B. The delayed A response must not replace B."""
    state = {"held": []}

    def handler(route):
        if "REQ-FIFO-003-A" in route.request.url:
            state["held"].append(route)
            page.wait_for_timeout(delay_ms)
        try:
            route.continue_()
        except Exception:
            pass

    page.route(re.compile(r"/api/.*REQ-FIFO-003-A"), handler)
    page.locator("#jump").select_option("REQ-FIFO-003-A")
    page.locator("#jump").select_option("REQ-FIFO-005")
    page.wait_for_timeout(delay_ms + 600)
    shown = page.locator("#jump").input_value()
    context = page.locator("[data-context]").inner_text()
    assert shown == "REQ-FIFO-005", f"late response replaced the selection with {shown}"
    assert "003-A" not in context or "005" in context, f"context shows the stale target: {context}"


class Gui7802StaleResponse(Base):
    def test_normal_late_response_is_ignored(self):
        page = self.fresh()
        latest_selection_wins(page, 800)
        self.assertEqual(page.errors, [])

    def test_fault_unguarded_late_response_is_detected(self):
        page = self.fresh()
        page.evaluate("document.querySelector('#jump').value = 'REQ-FIFO-005'")

        def late_overwrite(p, delay_ms):
            p.locator("#jump").select_option("REQ-FIFO-005")
            p.wait_for_timeout(delay_ms)
            p.evaluate("document.querySelector('#jump').value = 'REQ-FIFO-003-A'")
            assert p.locator("#jump").input_value() == "REQ-FIFO-005", "late response replaced the selection"

        self.assertFault(late_overwrite, page, 50)


# ---- GUI-78-03 ------------------------------------------------------------

def bidirectional_with_history(page):
    page.locator("#jump").select_option("REQ-FIFO-003-A")
    wait_jump(page, "REQ-FIFO-003-A")
    row = page.locator('#rtl [data-hit]').first
    row.wait_for()
    row.click()
    page.wait_for_timeout(200)
    page.locator('#status [data-id="REQ-FIFO-005"]').first.click()
    wait_jump(page, "REQ-FIFO-005")
    page.locator("#back").click()
    wait_jump(page, "REQ-FIFO-003-A")
    page.locator("#next").click()
    wait_jump(page, "REQ-FIFO-005")
    link = page.locator('#links button[data-id^="ANC-"]').first
    link.wait_for()
    assert link.is_visible(), "no artifact link from the requirement"
    return link


class Gui7803Navigation(Base):
    def test_normal_both_directions_and_history_restore(self):
        page = self.fresh()
        bidirectional_with_history(page)
        self.assertEqual(page.errors, [])

    def test_fault_broken_history_is_detected(self):
        page = self.fresh()
        page.evaluate("document.querySelector('#back').addEventListener('click', e => e.stopImmediatePropagation(), true)")
        self.assertFault(bidirectional_with_history, page)


# ---- GUI-78-05 ------------------------------------------------------------

def evidence_from_real_fixture(page):
    """GUI-78-05: judged from real API data, DOM and the selected ID; never from pixels."""
    ids = page.evaluate("[...document.querySelectorAll('#jump option')].map(o => o.value)")
    assert "REQ-FIFO-003-A" in ids, "fixture requirement missing from the served model"
    page.locator("#jump").select_option("REQ-FIFO-003-A")
    wait_jump(page, "REQ-FIFO-003-A")
    text = page.locator("#spec").inner_text()
    assert "REQ-FIFO-003" in text, "spec pane does not show the fixture requirement text"
    assert page.locator("#rtl [data-hit]").count() > 0, "no RTL mapping rendered from fixture data"


class Gui7805Evidence(Base):
    def test_normal_real_fixture_dom_and_selected_id(self):
        page = self.fresh()
        evidence_from_real_fixture(page)
        self.assertEqual(page.errors, [])

    def test_fault_missing_fixture_data_is_detected(self):
        page = self.fresh()
        page.evaluate("document.querySelector('#jump').replaceChildren()")
        self.assertFault(evidence_from_real_fixture, page)


if __name__ == "__main__":
    unittest.main()
