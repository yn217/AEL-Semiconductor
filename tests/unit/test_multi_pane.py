import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
from multi_pane import SelectionCoordinator

TK = ("rtl", "src", "s1", "p1")
PANES = {"L": {"tabKey": ("spec", "src", "s1", "p1")}, "R": {"tabKey": TK}}


def resp(c, kinds, **kw):
    d = {"token": c.selection["token"], "contextEpoch": c.context_epoch,
         "snapshotId": c.snapshot_id, "profileId": c.profile_id,
         "links": [{"paneId": "R", "tabKey": TK, "kind": k, "target": "t%d" % i}
                   for i, k in enumerate(kinds)]}
    d.update(kw)
    return d


def new():
    c = SelectionCoordinator("s1", "p1")
    c.user_select("req1", "L")
    return c


def test_direct_reveals_once():
    c = new()
    r = c.resolve(resp(c, ["direct"]), PANES)
    assert r["status"] == "accepted" and len(r["reveals"]) == 1
    assert r["reveals"][0]["token"] == c.selection["token"]
    assert c.reveal_event(r["reveals"][0]) is None and c.selection["stableId"] == "req1"


def test_late_response_discarded_100():
    c = SelectionCoordinator("s1", "p1")
    rs = []
    for i in range(100):
        c.user_select("r%d" % i, "L")
        rs.append(resp(c, ["direct"]))
    out = [c.resolve(x, PANES)["status"] for x in reversed(rs)]
    assert out.count("accepted") == 1 and out[0] == "accepted"
    assert c.selection["stableId"] == "r99"


def test_mismatch_discarded():
    c = new()
    for kw, why in [({"token": 0}, "token"), ({"contextEpoch": 9}, "contextEpoch"),
                    ({"snapshotId": "s0"}, "snapshot/profile"), ({"profileId": "p0"}, "snapshot/profile")]:
        r = c.resolve(resp(c, ["direct"], **kw), PANES)
        assert r["status"] == "discarded" and why in r["reasons"] and not r["reveals"]
    previous = resp(c, ["direct"], contextEpoch=0)
    c.change_context()
    assert c.selection is None and c.related == []
    assert c.resolve(previous, PANES)["status"] == "discarded"


def test_no_jump_cases():
    for k, o in {"candidate": "candidate-only", "indirect": "indirect-only"}.items():
        c = new()
        r = c.resolve(resp(c, [k]), PANES)
        assert r["outcomes"]["R"] == o and not r["reveals"] and r["related"]
    c = new()
    r = c.resolve(resp(c, ["direct", "direct"]), PANES)
    assert r["outcomes"]["R"] == "ambiguous" and not r["reveals"]
    c = new()
    assert c.resolve(resp(c, []), PANES)["outcomes"]["R"] == "missing"
    c = new()
    assert c.resolve(resp(c, ["weird"]), PANES)["outcomes"]["R"] == "unknown"


def test_tab_mismatch_and_follow_off():
    c = new()
    r = c.resolve(resp(c, ["direct"]), {"R": {"tabKey": ("rtl", "src", "s0", "p1")}})
    assert r["outcomes"]["R"] == "tab-mismatch" and not r["reveals"]
    r = c.resolve(resp(c, ["direct"]), {"R": {"tabKey": TK, "follow": False}})
    assert r["outcomes"]["R"] == "follow-off" and not r["reveals"] and r["related"]


def test_scroll_not_selection():
    c = new()
    n = len(c.history)
    assert c.manual_scroll("R") is None and len(c.history) == n
    assert c.selection["token"] == 1


def test_pin_retains_tab_but_updates_related():
    c = new()
    response = resp(c, ["direct"])
    response["links"][0]["tabKey"] = ("other", "src", "s1", "p1")
    result = c.resolve(response, {"R": {"tabKey": TK, "pinned": True}})
    assert result["outcomes"]["R"] == "pinned"
    assert not result["reveals"] and result["related"] == response["links"]
    response["links"][0]["tabKey"] = ("other", "src", "s0", "p1")
    assert c.resolve(response, {"R": {"tabKey": TK, "pinned": True}})["outcomes"]["R"] == "tab-mismatch"
    response = resp(c, ["direct"])
    response["links"][0].pop("target")
    assert c.resolve(response, PANES)["outcomes"]["R"] == "unknown"


def test_full_flow_run_and_unknown_not_confirmed():
    index = {"req1": [{"paneId": "R", "tabKey": TK, "kind": "direct", "target": "t0"}],
             "req2": [{"paneId": "R", "tabKey": TK, "kind": "weird", "target": "t1"}],
             "req3": []}
    c = SelectionCoordinator("s1", "p1")
    r = c.run("req1", "L", index, PANES)
    assert r["status"] == "accepted" and r["reveals"][0]["target"] == "t0"
    r = c.run("req2", "L", index, PANES)
    assert r["outcomes"]["R"] == "unknown" and not r["reveals"]
    r = c.run("req3", "L", index, PANES)
    assert r["outcomes"]["R"] == "missing" and not r["reveals"] and r["related"] == []
    sel = c.user_select("req1", "L")
    c.change_context(profile_id="p2")
    assert c.resolve(c.search(sel, index), PANES)["status"] == "discarded"


import unittest  # noqa: E402


class MultiPaneTests(unittest.TestCase):
    pass


def _wrap(fn):
    return lambda self: fn()


for _n, _f in list(globals().items()):
    if _n.startswith("test_") and callable(_f):
        setattr(MultiPaneTests, _n, _wrap(_f))


class MultiPanePanelTests(unittest.TestCase):
    def test_node_panel(self):
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.fail("node is required (not installed)")
        p = subprocess.run([node, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "multi_pane_panel.mjs")],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("multi-pane panel: ok", p.stdout)


class SelectionEventViewerTests(unittest.TestCase):
    def test_node_selection_event(self):
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.fail("node is required (not installed)")
        p = subprocess.run([node, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "selection_event.mjs")],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("selection-event: ok", p.stdout)


if __name__ == "__main__":
    unittest.main()
