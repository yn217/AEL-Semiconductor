import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import workspace_state as ws


def good():
    s = ws.default_state("p1")
    s["panes"] = [{"id": "left", "tabs": [
        {"id": "t1", "snapshotId": "s1", "viewState": {"anchor": "REQ-1", "scroll": 10, "cursor": 3, "fold": [], "search": "x", "extra": 1}},
        {"id": "t2", "snapshotId": "old", "viewState": {}}]}]
    s["updatedAt"] = "2026-12-22T00:00:00Z"
    return s


def restore(raw, project="p1"):
    return ws.restore_workspace(raw, project, {"s1", "s2"}, "s2")


class T(unittest.TestCase):
    def test_default_values(self):
        d = ws.default_state("p1")
        self.assertEqual(tuple(d), ws.FIELDS)
        self.assertEqual((d["paneRatios"], d["navigatorState"]["width"], d["drawerState"]["open"]), ([45, 55], 240, False))

    def test_roundtrip_and_unavailable_tab(self):
        state, diag = restore(good())
        tabs = state["panes"][0]["tabs"]
        self.assertEqual(tabs[0]["status"], "ready")
        self.assertEqual(set(tabs[0]["viewState"]), {"anchor", "scroll", "cursor", "fold", "search"})
        self.assertEqual(tabs[1]["status"], "unavailable")
        self.assertEqual(tabs[1]["switchToCurrent"], {"snapshotId": "s2", "requiresExplicitAction": True})
        self.assertEqual(tabs[1]["snapshotId"], "old")
        self.assertEqual([d["code"] for d in diag], ["snapshot-unavailable"])
        json.dumps(state)

    def test_other_project_not_restored(self):
        state, diag = restore(good(), "p2")
        self.assertEqual(state, ws.default_state("p2"))
        self.assertEqual(diag[0]["code"], "project-mismatch")

    def test_corrupt_inputs_give_defaults(self):
        for raw in (None, [], "x", 5):
            state, diag = restore(raw)
            self.assertEqual(state, ws.default_state("p1"))
            self.assertEqual(diag[0]["code"], "corrupt")
        raw = good(); del raw["history"]
        self.assertEqual(restore(raw)[1][0]["code"], "corrupt")
        raw = good(); raw["formatVersion"] = 99
        self.assertEqual(restore(raw)[1][0]["code"], "format-version")

    def test_field_level_recovery(self):
        raw = good()
        raw.update(layoutMode="triple", paneRatios=[10, 10], navigatorState={"open": True, "width": 999},
                   drawerState={"open": False, "height": 5})
        state, diag = restore(raw)
        self.assertEqual(state["layoutMode"], "split")
        self.assertEqual(state["paneRatios"], [45, 55])
        self.assertEqual(state["navigatorState"]["width"], 360)
        self.assertEqual(state["drawerState"]["height"], 120)
        self.assertEqual({d["field"] for d in diag if "field" in d}, {"layoutMode", "paneRatios"})

    def test_bad_pane_tab_dropped(self):
        raw = good()
        raw["panes"].append("x")
        raw["panes"][0]["tabs"].append({"snapshotId": "s1"})
        state, diag = restore(raw)
        self.assertEqual(len(state["panes"]), 1)
        self.assertEqual(len(state["panes"][0]["tabs"]), 2)
        codes = [d["code"] for d in diag]
        self.assertIn("pane", codes)
        self.assertIn("tab", codes)
        raw = good(); raw["panes"] = "x"
        self.assertEqual(restore(raw)[0]["panes"], [])

    def test_secrets_and_source_text_rejected(self):
        for path in (("context", "apiKey"), ("filters", "rtlText"), ("history", None)):
            raw = good()
            if path[1] is None:
                raw["history"] = [{"content": "module x"}]
            else:
                raw[path[0]] = {path[1]: "v"}
            state, diag = restore(raw)
            self.assertEqual(state, ws.default_state("p1"))
            self.assertEqual(diag[0]["code"], "forbidden-content")

    def test_input_not_mutated(self):
        raw = good(); before = copy.deepcopy(raw)
        restore(raw)
        self.assertEqual(raw, before)


if __name__ == "__main__":
    unittest.main()
