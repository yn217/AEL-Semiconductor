"""docs/70 acceptance (GUI-70-01..05, SYNC-D01..D07) on isolated in-memory fixtures.

Each ID has a normal test (real implementation meets the oracle) and a fault test
(a deliberately broken variant must be rejected by the same oracle). Expected values
come from docs/70, not from implementation output. Unimplemented items fail; nothing is skipped.
Run: python tests/test_multi_pane_acceptance.py
"""
import json
import os
import shutil
import subprocess
import sys
import traceback

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..")
sys.path.insert(0, ROOT)
from multi_pane import SelectionCoordinator  # noqa: E402

CTX = {"snapshotId": "s1", "profileId": "p1"}


def T(art, view="source", snap="s1", prof="p1"):
    return {"artifactId": art, "viewKind": view, "snapshotId": snap, "profileId": prof}


def workspace(ratio=40, extra_panes=()):
    panes = [
        {"id": "L", "tabs": [T("spec")], "activeTab": "spec|source|s1|p1", "viewState": {"scrollTop": 10}},
        {"id": "R", "tabs": [T("rtl"), T("tb")], "activeTab": "tb|source|s1|p1", "viewState": {"scrollTop": 99}},
    ] + list(extra_panes)
    return {"context": CTX, "panes": panes, "ratio": ratio}


def drive(ops, ws=None, **extra):
    node = shutil.which("node")
    if not node:
        raise AssertionError("node is required (not installed)")
    payload = json.dumps(dict({"workspace": ws or workspace(), "ops": ops}, **extra))
    p = subprocess.run([node, os.path.join(ROOT, "tests", "multi_pane_acceptance_driver.mjs")],
                       input=payload, capture_output=True, text=True, cwd=ROOT, timeout=60)
    if p.returncode != 0:
        raise AssertionError("driver failed: " + p.stderr.strip().splitlines()[-1])
    return json.loads(p.stdout)


def pane(ws, pid):
    return next(p for p in ws["panes"] if p["id"] == pid)


def layout_signature(ws):
    return {"ratio": ws["ratio"], "mode": ws["layoutMode"],
            "panes": [(p["id"], p["tabs"], p["activeTab"], p["viewState"]) for p in ws["panes"]]}


# ---- oracles shared by normal and fault tests -------------------------------------------------
def swap_oracle(before, after):
    """docs/70 6.3: tab sets and viewState are exchanged, ratio unchanged."""
    return (after["ratio"] == before["ratio"]
            and pane(after, "L")["tabs"] == pane(before, "R")["tabs"]
            and pane(after, "R")["tabs"] == pane(before, "L")["tabs"]
            and pane(after, "L")["viewState"] == pane(before, "R")["viewState"]
            and pane(after, "R")["viewState"] == pane(before, "L")["viewState"])


def last_only_oracle(accepted_ids, last_id):
    return accepted_ids == [last_id]


# ---- coordinator helpers ----------------------------------------------------------------------
TK_R = ("rtl", "source", "s1", "p1")
TK_L = ("spec", "source", "s1", "p1")
PANES = {"L": {"tabKey": TK_L}, "R": {"tabKey": TK_R}}


def response(c, pane_id="R", tab_key=TK_R, kind="direct", **kw):
    d = {"token": c.selection["token"], "contextEpoch": c.context_epoch, "snapshotId": c.snapshot_id,
         "profileId": c.profile_id, "links": [{"paneId": pane_id, "tabKey": tab_key, "kind": kind, "target": "T"}]}
    d.update(kw)
    return d


def hundred_selection_responses(c):
    rs = []
    for i in range(100):
        c.user_select("req-%d" % i, "L")
        rs.append(response(c))
    return rs


# ---- GUI-70-01 ---------------------------------------------------------------------------------
def test_gui_70_01_normal():
    c = SelectionCoordinator("s1", "p1")
    rs = hundred_selection_responses(c)
    accepted = [r["token"] for r in rs if c.resolve(r, PANES)["status"] == "accepted"]
    assert accepted == [100] and c.selection["stableId"] == "req-99"
    out = drive([["swap"]])
    assert swap_oracle(workspace_state(), out["final"])
    out = drive([["maximize", "R"], ["scroll", "R", 123], ["restore"]])
    assert pane(out["final"], "R")["viewState"]["scrollTop"] == 123 and out["final"]["ratio"] == 40
    assert pane(out["final"], "L")["viewState"]["scrollTop"] == 10


def test_gui_70_01_fault():
    ws = drive([])["final"]
    broken = json.loads(json.dumps(ws))
    broken["panes"][0]["tabs"], broken["panes"][1]["tabs"] = ws["panes"][1]["tabs"], ws["panes"][0]["tabs"]
    assert not swap_oracle(ws, broken), "tabs swapped but viewState kept must be rejected"
    broken["ratio"] = 50
    assert not swap_oracle(ws, broken)


def workspace_state():
    return drive([])["final"]


# ---- GUI-70-02 ---------------------------------------------------------------------------------
def test_gui_70_02_normal():
    c = SelectionCoordinator("s1", "p1")
    c.user_select("a", "L")
    stale = response(c)
    c.change_context(snapshot_id="s2")
    c.user_select("b", "L")
    assert c.resolve(stale, PANES)["status"] == "discarded"
    ok = response(c, tab_key=("rtl", "source", "s2", "p1"))
    r = c.resolve(ok, {"R": {"tabKey": ("rtl", "source", "s2", "p1")}})
    assert r["status"] == "accepted" and len(r["reveals"]) == 1
    out = drive([["issue", "R", "t1"], ["context", {"snapshotId": "s2", "profileId": "p1"}],
                 ["accept", {"token": "t1", "epoch": 0, "snapshotId": "s1", "profileId": "p1", "tabKey": "tb|source|s1|p1"}]])
    assert out["log"][-1]["res"]["accepted"] is False


def test_gui_70_02_fault():
    c = SelectionCoordinator("s1", "p1")
    c.user_select("a", "L")
    stale = response(c)
    c.change_context(snapshot_id="s2")
    c.user_select("b", "L")
    ok, reasons = c.accepts(response(c, snapshotId="s1"))
    assert not ok and "snapshot/profile" in reasons, "wrong-version response must not be shown"
    ok, _ = c.accepts(stale)
    assert not ok


# ---- GUI-70-03 ---------------------------------------------------------------------------------
def test_gui_70_03_normal():
    c = SelectionCoordinator("s1", "p1")
    c.user_select("req", "L")
    fwd = c.resolve(response(c), PANES)
    assert [r["paneId"] for r in fwd["reveals"]] == ["R"]
    c.user_select("code", "R")
    back = c.resolve(response(c, pane_id="L", tab_key=TK_L), PANES)
    assert [r["paneId"] for r in back["reveals"]] == ["L"]
    ops = [["record", "explicit"], ["scroll", "R", 7], ["select", {"id": "req-2"}], ["record", "explicit"],
           ["step", -1], ["step", 1]]
    out = drive(ops)
    assert pane(out["log"][4]["ws"], "R")["viewState"]["scrollTop"] == 99 and out["log"][4]["ws"]["selection"] is None
    assert pane(out["final"], "R")["viewState"]["scrollTop"] == 7 and out["final"]["selection"] == {"id": "req-2"}


def test_gui_70_03_fault():
    c = SelectionCoordinator("s1", "p1")
    c.user_select("code", "R")
    r = c.resolve(response(c, pane_id="L", tab_key=TK_L, kind="indirect"), PANES)
    assert not r["reveals"], "indirect-only link must not jump"
    out = drive([["record", "explicit"], ["scroll", "R", 7], ["record", "scroll"], ["record", "reveal"]])
    assert len(out["final"]["history"]) == 1, "scroll/reveal must not add history"
    out = drive([["record", "explicit"], ["select", {"id": "x"}], ["record", "explicit"], ["step", -1]],
                missing=["s1"])
    res = out["log"][-1]["res"]
    assert res["missing"]["reason"] == "snapshot-missing" and res["missing"]["action"] == "open-current"


# ---- GUI-70-04 / 05 (real browser) --------------------------------------------------------------
_browser_cache = {}


def browser_evidence():
    if "ev" in _browser_cache:
        return _browser_cache["ev"]
    node = shutil.which("node")
    if not node:
        raise AssertionError("node is required (not installed)")
    p = subprocess.run([node, os.path.join(ROOT, "tests", "workbench_multi_pane_acceptance_browser.cjs")],
                       capture_output=True, text=True, cwd=ROOT, timeout=600)
    if p.returncode != 0:
        raise AssertionError("browser run failed: " + (p.stderr.strip().splitlines() or ["?"])[-1])
    _browser_cache["ev"] = json.loads(p.stdout.strip().splitlines()[-1])
    return _browser_cache["ev"]


def matrix_complete(cases):
    have = {(c["width"], c["height"], c["zoom"], c["scheme"]) for c in cases}
    need = {(w, h, z, s) for w, h in ((1280, 720), (1920, 1080), (2560, 1440)) for z in (1, 1.25, 1.5)
            for s in ("light", "dark")}
    return need <= have


def evidence_is_dom_based(cases):
    return bool(cases) and all(
        c.get("selected") and isinstance(c.get("layout"), dict)
        and any(op.get("op") == "select" and op.get("id") == c["selected"]
                for op in c.get("operations", []))
        for c in cases)


def test_gui_70_04_normal():
    ev = browser_evidence()
    assert matrix_complete(ev["cases"])
    assert all(not c["layout"]["overflowX"] for c in ev["cases"])


def test_gui_70_04_fault():
    ev = {"cases": [{"width": 1280, "height": 720, "zoom": 1, "scheme": "light"}]}
    assert not matrix_complete(ev["cases"]), "partial matrix must not count as covered"


def test_gui_70_05_normal():
    ev = browser_evidence()
    assert evidence_is_dom_based(ev["cases"])


def test_gui_70_05_fault():
    assert not evidence_is_dom_based([{"width": 1280, "screenshot": "a.png"}]), "image-only evidence is invalid"
    assert not evidence_is_dom_based([])
    assert not evidence_is_dom_based([{"selected": "REQ-1", "layout": {}, "operations": []}])


# ---- SYNC-D01..D07 -----------------------------------------------------------------------------
def test_sync_d01_normal():
    c = SelectionCoordinator("s1", "p1")
    rs = hundred_selection_responses(c)
    acc = [r["token"] for r in reversed(rs) if c.resolve(r, PANES)["status"] == "accepted"]
    assert last_only_oracle(acc, 100)
    c2 = SelectionCoordinator("s1", "p1")
    c2.user_select("A", "L"); a = response(c2)
    c2.user_select("B", "L"); b = response(c2)
    assert c2.resolve(b, PANES)["status"] == "accepted" and c2.resolve(a, PANES)["status"] == "discarded"
    assert c2.selection["stableId"] == "B"


def test_sync_d01_fault():
    c = SelectionCoordinator("s1", "p1")
    rs = hundred_selection_responses(c)
    arrival_wins = [r["token"] for r in reversed(rs)]
    assert not last_only_oracle(arrival_wins, 100), "applying every response must be rejected"


def test_sync_d02_normal():
    out = drive([["follow", "R", False], ["reveal", "R", T("rtl"), {"scrollTop": 1}]])
    r = pane(out["final"], "R")
    assert out["log"][-1]["res"]["applied"] is False and r["viewState"]["scrollTop"] == 99 and r["activeTab"] == "tb|source|s1|p1"
    out = drive([["follow", "R", False], ["related", [{"id": "req-9"}]]])
    assert out["final"]["related"] == [{"id": "req-9"}]
    c = SelectionCoordinator("s1", "p1"); c.user_select("n", "L")
    res = c.resolve(response(c), {"R": {"tabKey": TK_R, "follow": False}})
    assert res["outcomes"]["R"] == "follow-off" and not res["reveals"] and res["related"]


def test_sync_d02_fault():
    out = drive([["reveal", "R", T("rtl"), {"scrollTop": 1}]])
    assert out["log"][-1]["res"]["applied"] is True and pane(out["final"], "R")["viewState"]["scrollTop"] == 1, \
        "Follow ON must move (otherwise the OFF test proves nothing)"


def test_sync_d03_normal():
    out = drive([["pin", "R", T("tb")], ["replace", "R", T("other")], ["reveal", "R", T("other"), {"scrollTop": 5}],
                 ["related", [{"id": "r"}]]])
    r = pane(out["final"], "R")
    assert out["log"][1]["res"]["error"] == "pinned" and [t["artifactId"] for t in r["tabs"]] == ["rtl", "tb"]
    assert r["activeTab"] == "tb|source|s1|p1" and out["log"][2]["res"]["applied"] is False
    assert out["final"]["related"] == [{"id": "r"}]


def test_sync_d03_fault():
    out = drive([["replace", "R", T("other")]])
    assert pane(out["final"], "R")["activeTab"] == "other|source|s1|p1", "unpinned tab is replaceable"


def test_sync_d04_normal():
    c = SelectionCoordinator("s1", "p1")
    c.user_select("req", "L")
    r = c.resolve(response(c), PANES)
    events = len(c.history)
    assert c.reveal_event(r["reveals"][0]) is None
    assert len(c.history) == events == 1 and c.selection["stableId"] == "req"
    out = drive([["record", "explicit"], ["reveal", "R", T("rtl"), {"scrollTop": 1}], ["scroll", "L", 5], ["record", "reveal"]])
    assert len(out["final"]["history"]) == 1


def test_sync_d04_fault():
    c = SelectionCoordinator("s1", "p1")
    c.user_select("req", "L")
    r = c.resolve(response(c), PANES)
    assert c.reveal_event(r["reveals"][0], user_initiated=True) is not None and len(c.history) == 2, \
        "a user-initiated event must count (loop detector is not vacuous)"


def test_sync_d05_normal():
    base = drive([])["final"]
    out = drive([["swap"], ["maximize", "R"], ["restore"], ["swap"]])["final"]
    assert layout_signature(out) == layout_signature(base)
    mid = drive([["swap"], ["maximize", "R"], ["restore"]])["final"]
    assert swap_oracle(base, mid)


def test_sync_d05_fault():
    base = drive([])["final"]
    mid = drive([["swap"]])["final"]
    assert layout_signature(mid) != layout_signature(base), "a single swap must differ from the original"
    lost = drive([["maximize", "R"], ["scroll", "R", 1], ["restore"]])["final"]
    assert layout_signature(lost) != layout_signature(base)


def test_sync_d06_normal():
    c = SelectionCoordinator("s1", "p1")
    c.user_select("a", "L")
    old = response(c)
    c.change_context(snapshot_id="s2")
    r = c.resolve(old, PANES)
    assert r["status"] == "discarded" and not r["reveals"]
    out = drive([["context", {"snapshotId": "s2", "profileId": "p1"}]])
    assert all(t.get("stale") for p in out["final"]["panes"] for t in p["tabs"]) and len(pane(out["final"], "R")["tabs"]) == 2
    out = drive([["context", {"snapshotId": "s2", "profileId": "p1"}], ["reveal", "R", T("rtl", snap="s1"), {"scrollTop": 3}]])
    assert out["log"][-1]["res"]["applied"] is False and pane(out["final"], "R")["viewState"]["scrollTop"] == 99, \
        "reveal targeting an old-snapshot tab must not move a pane after context change"


def test_sync_d06_fault():
    c = SelectionCoordinator("s1", "p1")
    c.user_select("a", "L")
    r = c.resolve(response(c), {"R": {"tabKey": ("rtl", "source", "s0", "p1")}})
    assert r["outcomes"]["R"] == "tab-mismatch" and not r["reveals"], "old-version tab must not be revealed"


def test_sync_d07_normal():
    third = {"id": "C", "tabs": [T("pattern")], "activeTab": "pattern|source|s1|p1", "viewState": {"scrollTop": 4}}
    ws = workspace(extra_panes=[third])
    out = drive([["retreat"]], ws=ws)["final"]
    assert out["layoutMode"] == "two"
    assert pane(out, "C")["tabs"] == [T("pattern")] and pane(out, "C")["viewState"]["scrollTop"] == 4
    assert [t["artifactId"] for t in pane(out, "R")["tabs"]] == ["rtl", "tb"]
    # docs/70 6.4: 3 panes need 360*3 + chrome(66) = 1146px; 1920 fits three, 1000 retreats to two.
    out = drive([["layout", 1920], ["scroll", "C", 8], ["layout", 1000]], ws=ws)
    assert out["log"][0]["ws"]["layoutMode"] == "three" and out["final"]["layoutMode"] == "two"
    assert len(out["final"]["panes"]) == 3 and pane(out["final"], "C")["viewState"]["scrollTop"] == 8
    assert pane(out["final"], "C")["tabs"] == [T("pattern")]
    out = drive([["maximize", "R"], ["retreat"]], ws=ws)["final"]
    assert out["layoutMode"] == "maximized", "retreat must not break a maximized pane"


def test_sync_d07_fault():
    third = {"id": "C", "tabs": [T("pattern")], "activeTab": "pattern|source|s1|p1", "viewState": {"scrollTop": 4}}
    out = drive([], ws=workspace(extra_panes=[third]))["final"]
    assert out["layoutMode"] == "two" and len(out["panes"]) == 3, "fixture must hold 3 panes so retention is observable"


def test_sync_d07_fault_unknown_width_no_retreat():
    out = drive([["layout", 1920], ["layout", None]], ws=workspace(extra_panes=[
        {"id": "C", "tabs": [T("pattern")], "activeTab": "pattern|source|s1|p1", "viewState": {"scrollTop": 4}}]))
    assert out["final"]["layoutMode"] == "three" and out["log"][-1]["res"]["error"] == "layout-unknown", \
        "an unmeasurable width must not force a retreat"
    third = {"id": "C", "tabs": [T("pattern")], "activeTab": "pattern|source|s1|p1", "viewState": {"scrollTop": 4}}
    out = drive([], ws=workspace(extra_panes=[third]))["final"]
    assert out["layoutMode"] == "two" and len(out["panes"]) == 3, "fixture must hold 3 panes so retention is observable"


import unittest  # noqa: E402


class MultiPaneAcceptanceTests(unittest.TestCase):
    pass


def _wrap(fn):
    return lambda self: fn()


for _n, _f in list(globals().items()):
    if _n.startswith("test_") and callable(_f):
        setattr(MultiPaneAcceptanceTests, _n, _wrap(_f))


if __name__ == "__main__":
    failed = []
    for name, fn in sorted(list(globals().items())):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS", name)
            except Exception as e:  # noqa: BLE001
                failed.append(name)
                print("FAIL", name, "-", type(e).__name__, str(e).splitlines()[0] if str(e) else traceback.format_exc().splitlines()[-1])
    print("%d failed" % len(failed))
    sys.exit(1 if failed else 0)
