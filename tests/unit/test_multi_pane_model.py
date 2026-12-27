import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import multi_pane_model as m


def tab(tid, art="A", view="spec_document", snap="S1", prof="P1", **extra):
    return {"tabId": tid, "artifactId": art, "viewKind": view, "snapshotId": snap, "profileId": prof, "pinned": False, "viewState": {}, **extra}


def workspace():
    return {
        "context": {"snapshotId": "S1", "profileId": "P1"},
        "panes": [
            {"id": "L", "activeTabId": "t1", "tabs": [tab("t1")], "widthRatio": 45, "scrollState": {}, "focused": True, "followMode": "on"},
            {"id": "R", "activeTabId": "t2", "tabs": [tab("t2", art="B", view="sv_source")], "widthRatio": 55, "scrollState": {}, "focused": False, "followMode": "on"},
        ],
        "activePaneId": "L", "layoutMode": "two", "history": [], "historyIndex": -1, "selection": None, "contextEpoch": 0,
    }


class MultiPaneModel(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(m.validate_workspace(workspace()), [])
        ws = workspace(); ws["layoutMode"] = "maximized"
        self.assertEqual(m.validate_workspace(ws), [])

    def test_three_is_m3(self):
        ws = workspace(); ws["layoutMode"] = "three"
        self.assertTrue(m.validate_workspace(ws))
        self.assertEqual(m.validate_workspace(ws, "M3"), [])
        ws["layoutMode"] = "four"
        self.assertTrue(m.validate_workspace(ws, "M3"))

    def test_missing_and_bad_fields(self):
        ws = workspace(); del ws["selection"]
        self.assertIn("missing field: selection", m.validate_workspace(ws))
        for field, value in (("contextEpoch", -1), ("contextEpoch", True), ("activePaneId", "X"), ("historyIndex", 0), ("history", {})):
            ws = workspace(); ws[field] = value
            self.assertTrue(m.validate_workspace(ws), field)
        ws = workspace(); ws["history"] = [{}]; ws["historyIndex"] = 1
        self.assertTrue(m.validate_workspace(ws))
        ws["historyIndex"] = 0
        self.assertEqual(m.validate_workspace(ws), [])

    def test_pane_and_tab_fields_of_docs07(self):
        for i, (field, value) in enumerate((("widthRatio", "45"), ("widthRatio", True), ("widthRatio", None), ("scrollState", []), ("focused", "yes"), ("focused", None))):
            ws = workspace(); ws["panes"][0][field] = value
            self.assertTrue(any(field in e for e in m.validate_workspace(ws)), (field, value))
        for field in ("widthRatio", "scrollState", "focused"):
            ws = workspace(); del ws["panes"][0][field]
            self.assertTrue(any(field in e for e in m.validate_workspace(ws)), field)
        for field, value in (("viewState", []), ("viewState", None), ("anchorId", ""), ("anchorId", 3)):
            ws = workspace(); ws["panes"][0]["tabs"][0][field] = value
            self.assertTrue(any(field in e for e in m.validate_workspace(ws)), (field, value))
        ws = workspace(); del ws["panes"][0]["tabs"][0]["viewState"]
        self.assertTrue(any("viewState" in e for e in m.validate_workspace(ws)))
        ws = workspace(); ws["panes"][0]["tabs"][0]["anchorId"] = "REQ-1"
        self.assertEqual(m.validate_workspace(ws), [])

    def test_view_kind_enumeration(self):
        for kind in m.VIEW_KINDS:
            ws = workspace(); ws["panes"][0]["tabs"][0]["viewKind"] = kind
            self.assertEqual(m.validate_workspace(ws), [], kind)
        ws = workspace(); ws["panes"][0]["tabs"][0]["viewKind"] = "spec"
        self.assertTrue(any("viewKind" in e for e in m.validate_workspace(ws)))

    def test_follow_mode_on_off_only(self):
        ws = workspace(); ws["panes"][0]["followMode"] = "auto"
        self.assertTrue(m.validate_workspace(ws))

    def test_tab_key(self):
        self.assertEqual(m.tab_key(tab("t")), ("A", "spec_document", "S1", "P1"))
        self.assertEqual(m.tab_key(tab("t", instanceRef="top.u0"))[-1], "top.u0")
        self.assertNotEqual(m.tab_key(tab("t", snap="S2")), m.tab_key(tab("t")))
        self.assertNotEqual(m.tab_key(tab("t", prof="P2")), m.tab_key(tab("t")))
        with self.assertRaises(ValueError):
            m.tab_key({k: v for k, v in tab("t").items() if k != "profileId"})
        with self.assertRaises(ValueError):
            m.tab_key(tab("t", snap=""))
        with self.assertRaises(ValueError):
            m.tab_key(tab("t", instanceRef=""))

    def test_duplicate_tab_key_and_ids(self):
        ws = workspace(); ws["panes"][1]["tabs"].append(tab("t3", art="B", view="sv_source"))
        self.assertTrue(any("duplicate TabKey" in e for e in m.validate_workspace(ws)))
        ws = workspace(); ws["panes"][1]["tabs"].append(tab("t1", art="C"))
        self.assertTrue(any("duplicate tabId" in e for e in m.validate_workspace(ws)))
        ws = workspace(); ws["panes"][1]["tabs"].append(tab("t3", art="B", view="sv_source", instanceRef="u0"))
        self.assertEqual(m.validate_workspace(ws), [])

    def test_active_tab_must_exist(self):
        ws = workspace(); ws["panes"][0]["activeTabId"] = "zzz"
        self.assertTrue(m.validate_workspace(ws))

    def test_pin_only_blocks_replacement(self):
        self.assertTrue(m.can_replace_tab(tab("t")))
        self.assertFalse(m.can_replace_tab(tab("t", pinned=True)))
        ws = workspace(); ws["panes"][0]["tabs"][0]["pinned"] = True
        self.assertEqual(m.follow_targets(ws), ["t1", "t2"])

    def test_old_version_kept_but_not_followed(self):
        ws = workspace(); ws["panes"][0]["tabs"].append(tab("old", snap="S0"))
        self.assertEqual(m.validate_workspace(ws), [])
        self.assertEqual(m.tab_currency(ws["panes"][0]["tabs"][1], ws["context"]), "stale")
        self.assertNotIn("old", m.follow_targets(ws))
        ws2 = copy.deepcopy(ws)
        ws2["panes"][0]["tabs"][1].update(snapshotId="S1", profileId="P2")
        self.assertNotIn("old", m.follow_targets(ws2))

    def test_unknown_context_not_guessed(self):
        ws = workspace(); ws["context"] = {"snapshotId": "S1"}
        self.assertEqual(m.tab_currency(tab("t"), ws["context"]), "unknown")
        self.assertEqual(m.follow_targets(ws), [])

    def test_follow_off_excluded(self):
        ws = workspace(); ws["panes"][1]["followMode"] = "off"
        self.assertEqual(m.follow_targets(ws), ["t1"])


class ThreePaneNodeTests(unittest.TestCase):
    def test_hidden_pane_state_and_unknown_layout(self):
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.fail("node is required (not installed)")
        p = subprocess.run([node, str(Path(__file__).resolve().parents[1] / "multi_pane_state.mjs")],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("multi-pane state: ok", p.stdout)


if __name__ == "__main__":
    unittest.main()
