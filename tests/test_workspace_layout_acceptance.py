"""docs/77 acceptance (GUI-77-01..05, LAY-D01..D06) against isolated state.

Expected values come from docs/77 (sections 6.1-6.4), not from implementation
output. Items whose UI is not implemented fail on purpose (no skip/xfail).
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import workspace_state as ws

SNAPS = {"s1", "s2"}


def js(expr):
    code = ("import * as L from './viewer/state/workspace-layout.mjs';"
            f"console.log(JSON.stringify({expr}))")
    out = subprocess.run(["node", "--input-type=module", "-e", code], cwd=ROOT,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def state(project="p1", **over):
    s = ws.default_state(project)
    s["panes"] = [{"id": "left", "tabs": [{"id": "t1", "snapshotId": "s1",
                   "viewState": {"anchor": "REQ-1", "scroll": 120, "cursor": 4, "fold": [], "search": "q"}}]},
                  {"id": "right", "tabs": [{"id": "t2", "snapshotId": "s1", "viewState": {"scroll": 9}}]}]
    s["paneRatios"] = [30, 70]
    s["updatedAt"] = "2026-12-22T00:00:00Z"
    s.update(over)
    return s


def restore(raw, project="p1", snaps=SNAPS):
    return ws.restore_workspace(raw, project, snaps, "s2")


class LayoutD(unittest.TestCase):
    def test_d01_default_dimensions_and_ratio(self):
        d = ws.default_state("p")
        self.assertEqual((d["paneRatios"], d["navigatorState"]["width"], d["drawerState"]["open"]), ([45, 55], 240, False))
        dims = js("L.DIMENSIONS")
        for k, v in dict(app=44, context=36, compareToolbar=36, paneTabs=34, location=28, trace=32, status=26,
                         navigator=240, navigatorMin=180, navigatorMax=360, navigatorCollapsed=40,
                         dividerHit=8, bodyMinHeight=240, paneMinWidth=360, drawerMin=120, drawerMax=480).items():
            self.assertEqual(dims[k], v, k)
        self.assertEqual(dims["defaultRatio"], [45, 55])
        w = js("L.splitPaneWidths(1920-240)")
        self.assertAlmostEqual(w["left"] / (w["left"] + w["right"]), 0.45, places=6)

    def test_d01_invalid_dimensions_and_ratio(self):
        # fault: extreme ratio is clamped so each pane keeps the 360px minimum
        usable = 1920 - 240 - 8
        for ratio in (0, 1, 99, 100, -50, 500):
            w = js(f"L.splitPaneWidths(1920-240,{ratio})")
            self.assertGreaterEqual(w["left"], 360, ratio)
            self.assertGreaterEqual(w["right"], 360, ratio)
            self.assertAlmostEqual(w["left"] + w["right"], usable, places=6)
        # fault: too narrow for two panes -> no split widths
        self.assertIsNone(js("L.splitPaneWidths(700)"))
        # fault: navigator width outside 180..360 is clamped; non-numeric falls back to 240
        self.assertEqual(js("L.navigatorWidth(50,false)"), 180)
        self.assertEqual(js("L.navigatorWidth(9999,false)"), 360)
        self.assertEqual(js("L.navigatorWidth('x',false)"), 240)
        # fault: persisted invalid ratios / navigator width / drawer fall back to defaults
        for bad in ([1, 1], [0, 100], "x", [45], None):
            s, diag = restore(state(paneRatios=bad))
            self.assertEqual(s["paneRatios"], [45, 55], bad)
            self.assertTrue(any(d.get("field") == "paneRatios" for d in diag), bad)
        s, _ = restore(state(navigatorState={"width": 9999}))
        self.assertLessEqual(s["navigatorState"]["width"], 360)
        self.assertNotEqual(ws.default_state("p")["paneRatios"], [50, 50])

    def test_d02_viewport_change_keeps_operations(self):
        big = js("L.computeWorkspaceLayout({width:1920,height:1080})")
        small = js("L.computeWorkspaceLayout({width:1280,height:720})")
        self.assertEqual((big["mode"], big["navigator"]), ("split", 240))
        self.assertEqual((small["mode"], small["navigator"]), ("split", 40))
        narrow = js("L.computeWorkspaceLayout({width:900,height:720,navigatorCollapsed:false})")
        self.assertEqual(narrow["mode"], "single")
        kept = js("L.switchSinglePane({activePane:'left',tabs:['a','b'],pos:7,sel:'REQ-1'},'right')")
        self.assertEqual({k: v for k, v in kept.items() if k != "activePane"},
                         {"tabs": ["a", "b"], "pos": 7, "sel": "REQ-1"})
        # fault: invalid viewport reports unknown, invalid target is ignored
        self.assertEqual(js("L.computeWorkspaceLayout({width:0,height:720})")["status"], "unknown")
        self.assertEqual(js("L.switchSinglePane({activePane:'left'},'x')"), {"activePane": "left"})

    def test_d03_drawer_keeps_body_minimum(self):
        for h in (720, 1080, 1440):
            r = js(f"L.drawerHeight(480,{h})")
            if r["status"] == "ok":
                self.assertGreaterEqual(h - 236 - r["height"], 240)
                self.assertTrue(120 <= r["height"] <= 480)
        self.assertEqual(js("L.drawerHeight(480,720)")["height"], 244)
        # fault: too short viewport cannot open a drawer at all
        self.assertEqual(js("L.drawerHeight(200,500)")["status"], "unavailable")
        self.assertEqual(restore(state(drawerState={"open": True, "height": 9999}))[0]["drawerState"]["height"], 480)

    def test_d04_restart_restores_tabs_and_position(self):
        raw = state()
        restored, diag = restore(json.loads(json.dumps(raw)))
        self.assertEqual(diag, [])
        self.assertEqual(restored["paneRatios"], [30, 70])
        self.assertEqual(restored["panes"][0]["tabs"][0]["viewState"], raw["panes"][0]["tabs"][0]["viewState"])
        self.assertEqual([t["id"] for p in restored["panes"] for t in p["tabs"]], ["t1", "t2"])
        # fault: vanished snapshot -> unavailable, never silently switched
        gone, diag = restore(raw, snaps={"s2"})
        tab = gone["panes"][0]["tabs"][0]
        self.assertEqual((tab["status"], tab["snapshotId"]), ("unavailable", "s1"))
        self.assertTrue(tab["switchToCurrent"]["requiresExplicitAction"])

    def test_d05_corrupt_settings_recover(self):
        for raw in (None, "invalid-json", [], 7, {}):
            s, diag = restore(raw)
            self.assertEqual(s, ws.default_state("p1"))
            self.assertTrue(diag)
        bad = state(); bad["paneRatios"] = [1, 1]
        s, diag = restore(bad)
        self.assertEqual(s["paneRatios"], [45, 55])
        self.assertTrue(any(d.get("field") == "paneRatios" for d in diag))
        leak = state(); leak["context"] = {"apiKey": "x"}
        self.assertEqual(restore(leak)[0], ws.default_state("p1"))

    def test_d06_other_project_not_restored(self):
        s, diag = restore(state("p1"), project="p2")
        self.assertEqual(s, ws.default_state("p2"))
        self.assertEqual(diag[0]["code"], "project-mismatch")
        self.assertEqual(s["panes"], [])


class GuiModel(unittest.TestCase):
    def test_gui01_model_restore_and_narrow_nav(self):
        self.assertEqual(restore(state())[0]["paneRatios"], [30, 70])
        self.assertEqual(restore({"formatVersion": 99})[1][0]["code"], "project-mismatch")
        self.assertEqual(js("L.navigatorDefault(1280)"), "collapsed")
        self.assertEqual(js("L.navigatorDefault(1920)"), "open")

    def test_gui04_viewport_matrix_model(self):
        # CSS px: 125%/150% of a physical size shrink the viewport.
        for w, h in ((1280, 720), (1920, 1080), (2560, 1440), (1536, 864), (1280, 720)):
            r = js(f"L.computeWorkspaceLayout({{width:{w},height:{h}}})")
            self.assertEqual(r["status"], "ok")
            self.assertGreaterEqual(r["body"], 240, (w, h))
        self.assertEqual(js("L.computeWorkspaceLayout({width:2560/1.5,height:1440/1.5})")["status"], "ok")


class DomVariables(unittest.TestCase):
    def dom(self, expr):
        code = ("import * as D from './viewer/state/workspace-layout-dom.mjs';"
                f"console.log(JSON.stringify({expr}))")
        out = subprocess.run(["node", "--input-type=module", "-e", code], cwd=ROOT,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_variables_follow_dimensions(self):
        v = self.dom("D.layoutVariables({status:'ok'},1080,150).vars")
        self.assertEqual((v["--ws-app"], v["--ws-status"], v["--ws-drawer"], v["--ws-body-min"]),
                         ("44px", "26px", "150px", "240px"))
        self.assertEqual(self.dom("D.layoutVariables({},1080,9999).vars['--ws-drawer']"), "480px")

    def test_drawer_variable_omitted_when_unavailable_or_unknown(self):
        for h in (500, "null", "'x'", -1):
            v = self.dom(f"D.layoutVariables({{}},{h},150).vars")
            self.assertNotIn("--ws-drawer", v, h)


class GuiBrowser(unittest.TestCase):
    """Real-browser items. They fail until viewer/app/app.js uses WorkspaceState."""

    def run_page(self, fn, width=1280, height=720, scheme="light", dpr=1):
        from browser_pattern_sections import fixture_server, sync_playwright
        with fixture_server() as url, sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            try:
                ctx = browser.new_context(viewport={"width": width, "height": height}, color_scheme=scheme,
                                          device_scale_factor=dpr)
                page = ctx.new_page()
                page.goto(url)
                page.locator("#jump option[value='REQ-FIFO-003']").wait_for(state="attached")
                return fn(page, ctx, url)
            finally:
                browser.close()

    def test_gui01_browser_nav_collapsed_at_1280(self):
        def fn(page, ctx, url):
            self.assertEqual(page.locator("#navigator-toggle").get_attribute("aria-expanded"), "false")
        self.run_page(fn)

    BARS = {"body>header": 44, "#work-mode": 36, "#work-commands": 36, "#spec-tabs": 34,
            "#artifact-tabs": 34, "#trace-dock>header": 32, "body>footer": 26}

    def measure(self, page):
        return page.evaluate("""(bars) => Object.fromEntries(Object.keys(bars).map(
            s => [s, document.querySelector(s).getBoundingClientRect().height]))""", self.BARS)

    def test_dimensions_bar_heights_in_css_px(self):
        for w, h, dpr in ((1280, 720, 1), (1920, 1080, 1), (1920, 1080, 2), (1440, 900, 1.5)):
            def fn(page, ctx, url):
                got = self.measure(page)
                for sel, want in self.BARS.items():
                    self.assertAlmostEqual(got[sel], want, delta=0.5, msg=(sel, w, h, dpr))
                self.assertEqual(page.evaluate("[innerWidth, innerHeight]"), [w, h])
            self.run_page(fn, w, h, dpr=dpr)

    def test_viewport_wiring_and_navigator_default(self):
        def fn(page, ctx, url):
            root = page.evaluate("""() => ({mode: document.documentElement.dataset.layoutMode,
                nav: document.documentElement.dataset.navigatorDefault,
                body: getComputedStyle(document.documentElement).getPropertyValue('--ws-body-min')})""")
            self.assertEqual(root, {"mode": "split", "nav": "open", "body": "240px"})
            self.assertEqual(page.locator("#navigator-toggle").get_attribute("aria-expanded"), "true")
            page.set_viewport_size({"width": 1280, "height": 720})
            page.wait_for_function("() => document.documentElement.dataset.navigatorDefault==='collapsed'")
        self.run_page(fn, 1920, 1080)

    def test_body_minimum_and_pane_minimum(self):
        for w, h in ((1280, 720), (1920, 1080)):
            def fn(page, ctx, url):
                self.assertGreaterEqual(page.locator("#work-area").bounding_box()["height"], 240, (w, h))
                for sel in ("#spec", "#rtl"):
                    self.assertGreaterEqual(page.locator(sel).bounding_box()["width"], 300, (sel, w, h))
                panes = page.evaluate("""() => [...document.querySelectorAll('#workspace>section')]
                    .map(s => s.getBoundingClientRect().width)""")
                self.assertTrue(all(x >= 360 for x in panes), (panes, w, h))
            self.run_page(fn, w, h)

    def test_drawer_clamped_and_blocked(self):
        def fn(page, ctx, url):
            page.locator("[data-trace-toggle]").click()
            body = page.locator("#trace-dock-body")
            body.wait_for(state="visible")
            h = body.bounding_box()["height"]
            self.assertTrue(120 <= h <= 480, h)
            self.assertGreaterEqual(page.locator("#work-area").bounding_box()["height"], 240)
        for vh in (720, 1080, 1440):
            self.run_page(fn, 1920, vh)

        def short(page, ctx, url):
            self.assertEqual(page.evaluate("document.documentElement.dataset.drawerStatus"), "unavailable")
            self.assertTrue(page.locator("[data-trace-toggle]").is_disabled())
        self.run_page(short, 1280, 500)

    def test_gui01_browser_restart_restores_pane_ratio(self):
        def fn(page, ctx, url):
            divider = page.locator("#workspace > input")
            divider.focus()
            divider.press("ArrowRight")
            wanted = divider.get_attribute("aria-valuenow")
            page.wait_for_function("""() => Object.keys(localStorage).some(
              k => k.startsWith('sael:workspace:v1:'))""")
            page.reload()
            page.wait_for_function("""v => document.querySelector('#workspace > input')
              .getAttribute('aria-valuenow') === v""", arg=wanted)
            self.assertEqual(page.locator("html").get_attribute("data-workspace-state"), "ok")
        self.run_page(fn, 1920, 1080)

    def test_gui02_stale_response_not_displayed(self):
        def fn(page, ctx, url):
            result = page.evaluate("""async () => {
              const {createSelectionContext} = await import('/state/selection-context.mjs');
              const ctx = createSelectionContext({project:'p', revisionId:'s1', profile:'d'});
              ctx.select('Requirement','old');
              const ticket = ctx.begin('source');
              ctx.select('Requirement','new');
              return {accepted:ctx.finish(ticket,'ok','old source'), view:ctx.view('source')};
            }""")
            self.assertFalse(result["accepted"])
            self.assertIsNone(result["view"])
            self.assertTrue(page.locator("html").get_attribute("data-snapshot-id"))
        self.run_page(fn)

    def test_gui03_bidirectional_jump_and_history(self):
        def fn(page, ctx, url):
            page.locator("#jump").select_option("REQ-FIFO-003")
            page.locator("#links button[data-id]").first.click()
            page.locator("#rtl [data-linked='1'] mark").first.wait_for()
            page.go_back()
            self.assertEqual(page.locator("#jump").input_value(), "REQ-FIFO-003")
        self.run_page(fn, 1920, 1080)

    def test_gui04_browser_matrix_light_dark(self):
        for w, h in ((1280, 720), (1920, 1080), (2560, 1440)):
            for scheme in ("light", "dark"):
                def fn(page, ctx, url):
                    box = page.locator("#spec").bounding_box()
                    self.assertTrue(box and box["width"] > 0 and box["height"] > 0, (w, h, scheme))
                    page.locator("#jump").select_option("REQ-FIFO-003")
                    self.assertEqual(page.locator("#jump").input_value(), "REQ-FIFO-003")
                self.run_page(fn, w, h, scheme)

    def test_gui05_evaluates_dom_and_selected_id(self):
        def fn(page, ctx, url):
            page.locator("#jump").select_option("REQ-FIFO-002")
            page.wait_for_function("() => new URLSearchParams(location.hash.slice(1)).get('req')==='REQ-FIFO-002'")
        self.run_page(fn)


if __name__ == "__main__":
    unittest.main()
