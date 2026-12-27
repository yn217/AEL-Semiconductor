"""GUI-004 (#646) WB-T acceptance subset checkable against viewer/state/workspace-layout.mjs.

Expected values come from docs/77 dimensions (pane min 360, body min 240), not from
the issue's provisional candidates (pane min 280, header 48). Items whose UI does
not exist are expected failures so they report 'unexpected success' once built.
"""
import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def js(expr):
    code = ("import * as L from './viewer/state/workspace-layout.mjs';"
            f"console.log(JSON.stringify({expr}))")
    out = subprocess.run(["node", "--input-type=module", "-e", code], cwd=ROOT,
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


class WbLayout(unittest.TestCase):
    def test_wbt05_resize_respects_pane_minimum(self):
        for ratio in (0, 5, 50, 95, 100):
            w = js(f"L.splitPaneWidths(1680,{ratio})")
            self.assertGreaterEqual(w["left"], 360 - 1e-6, ratio)
            self.assertGreaterEqual(w["right"], 360 - 1e-6, ratio)
        self.assertIsNone(js("L.splitPaneWidths(700,50)"))

    def test_wbt07_narrow_width_keeps_both_panes_state(self):
        r = js("L.computeWorkspaceLayout({width:900,height:720,navigatorCollapsed:false})")
        self.assertEqual(r["mode"], "single")
        kept = js("L.switchSinglePane({activePane:'left',tabs:['a'],sel:'REQ-1',pos:7},'right')")
        self.assertEqual((kept["tabs"], kept["sel"], kept["pos"]), (["a"], "REQ-1", 7))

    def test_wbt08_zoom_viewports_report_instead_of_hiding(self):
        for zoom, mode in ((1.25, "split"), (1.5, "split"), (2, "single")):
            r = js(f"L.computeWorkspaceLayout({{width:1280/{zoom},height:720/{zoom}}})")
            self.assertEqual(r["status"], "ok", zoom)
            self.assertEqual(r["mode"], mode, zoom)
        self.assertTrue(js("L.computeWorkspaceLayout({width:640,height:360})")["bodyBelowMinimum"])
        self.assertFalse(js("L.computeWorkspaceLayout({width:1920,height:1080})")["bodyBelowMinimum"])

    def test_wbt06_dock_height_bounds_and_unavailable(self):
        self.assertEqual(js("L.drawerHeight(9999,1440)")["height"], 480)
        self.assertEqual(js("L.drawerHeight(10,1440)")["height"], 120)
        self.assertEqual(js("L.drawerHeight(200,500)")["status"], "unavailable")

    @unittest.expectedFailure
    def test_wbt04_top_bottom_comparison_orientation(self):
        r = js("L.computeWorkspaceLayout({width:1920,height:1080,orientation:'vertical'})")
        self.assertEqual(r.get("orientation"), "vertical")

    @unittest.expectedFailure
    def test_wbt12_selection_sync_toggle_exists(self):
        self.assertTrue(js("typeof L.setSelectionSync==='function'"))

    @unittest.expectedFailure
    def test_wbt07_narrow_width_proposes_dock_below(self):
        r = js("L.computeWorkspaceLayout({width:900,height:720})")
        self.assertEqual(r.get("dockPlacement"), "bottom")


if __name__ == "__main__":
    unittest.main()
