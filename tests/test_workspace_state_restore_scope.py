import tests  # checkout bootstrap
import unittest

from sael.core.workspace_state import default_state, restore_workspace, switch_tab_to_current


class WorkspaceRestoreScope(unittest.TestCase):
    def test_missing_snapshot_and_profile_require_explicit_switch(self):
        raw = default_state("P1")
        raw["context"] = {"projectId": "P1", "profileId": "default", "snapshotId": "S1"}
        raw["panes"] = [{"id": "left", "activeTab": "A1", "tabs": [
            {"id": "A1", "snapshotId": "S1", "profileId": "default",
             "viewState": {"anchor": "ANC-1", "scroll": {"top": 42}, "cursor": {"line": 3},
                           "fold": ["F1"], "search": {"active": True, "matchIndex": 2, "query": "private"}}},
            {"id": "A2", "snapshotId": "S2", "profileId": "other", "viewState": {}}]}]
        state, diagnostics = restore_workspace(raw, "P1", {"S2"}, "S2", "default")
        tabs = state["panes"][0]["tabs"]
        self.assertEqual([t["status"] for t in tabs], ["unavailable", "unavailable"])
        self.assertEqual(tabs[0]["viewState"]["search"], {"active": True, "matchIndex": 2})
        self.assertEqual(state["panes"][0]["activeTab"], "A1")
        self.assertEqual(len(diagnostics), 2)
        self.assertIsNone(switch_tab_to_current(tabs[0], "S2", "default"))
        switched = switch_tab_to_current(tabs[0], "S2", "default", confirmed=True)
        self.assertEqual((switched["snapshotId"], switched["status"]), ("S2", "ready"))
        self.assertEqual(tabs[0]["snapshotId"], "S1")

    def test_foreign_and_corrupt_state_never_restores(self):
        raw = default_state("P1")
        raw["context"] = {"profileId": "other"}
        state, diagnostics = restore_workspace(raw, "P1", {"S2"}, "S2", "default")
        self.assertEqual(state, default_state("P1"))
        self.assertEqual(diagnostics[0]["code"], "profile-mismatch")
        raw["context"] = {}
        raw["formatVersion"] = True
        self.assertEqual(restore_workspace(raw, "P1", {"S2"}, "S2")[1][0]["code"], "format-version")
        raw["formatVersion"] = 1
        raw["panes"] = [{"id": "left", "tabs": [{"id": "A1", "snapshotId": []}]}]
        self.assertEqual(restore_workspace(raw, "P1", {"S2"}, "S2")[0]["panes"][0]["tabs"][0]["status"],
                         "unavailable")


if __name__ == "__main__":
    unittest.main()
