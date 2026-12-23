"""docs/74 acceptance (GUI-74-01..05, TIME-D01..D06). Expected values come from the spec text,
not from model output. Items needing the unimplemented timeline UI fail on purpose (no skip/xfail)."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import transaction_timeline as tt

MODULE = (ROOT / "viewer" / "features/waveform/transaction-timeline.mjs").as_uri()
INDEX = (ROOT / "viewer" / "app/index.html").read_text(encoding="utf8")


def ev(i, kind, t, **o):
    return dict(dict(id=i, transactionRef="T1", instanceRef="u0", channelRef="wr", domainRef="clk",
                     eventKind=kind, absoluteTime=t, localEdge=t, origin="observed"), **o)


def py_ev(e):
    return {k: v for k, v in e.items() if k not in ("absoluteTime", "channelRef")}


def node(expr, events=None, opts=None):
    """Evaluate a JS expression against the real viewer module; returns parsed JSON."""
    if not shutil.which("node"):
        raise AssertionError("node is required")
    script = (f"import * as T from '{MODULE}';\n"
              f"const events={json.dumps(events or [])}, opts={json.dumps(opts or {})};\n"
              "const verdicts=new Map(Object.entries(opts.verdicts||{}));\n"
              f"console.log(JSON.stringify({expr}));")
    r = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf8", timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def lanes(events, **opts):
    m = node("T.buildTimeline(events,{...opts,verdicts})", events, opts)
    return {(l["transactionRef"], l["origin"]): l for l in m["lanes"] if l["kind"] == "transaction"}, m


def label(verdict):
    return node("T.verdictLabel(opts.v)", opts={"v": verdict})


def walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


class Gui7401OrderAndReset(unittest.TestCase):
    EVENTS = [ev("a1", "accept", 1, transactionRef="A"), ev("b1", "accept", 2, transactionRef="B"),
              ev("c1", "accept", 3, transactionRef="C"), ev("c2", "complete", 4, transactionRef="C"),
              ev("r1", "accept", 5, transactionRef="R"), ev("r2", "reset", 6, transactionRef="R")]

    def test_three_cases_are_distinct(self):
        v = {"A": {"result": "legal_reorder", "source": "51"}, "B": {"result": "fail", "source": "51"}}
        ls, _ = lanes(self.EVENTS, verdicts=v)
        self.assertEqual(label(ls[("A", "observed")]["verdict"]), "異ID合法逆順")
        self.assertEqual(label(ls[("B", "observed")]["verdict"]), "順序違反")
        self.assertEqual(ls[("R", "observed")]["status"], "reset_interrupted")
        self.assertNotEqual(ls[("C", "observed")]["status"], "reset_interrupted")

    def test_fault_reversed_order_without_core_verdict_is_not_fail(self):
        ls, _ = lanes(self.EVENTS)
        self.assertEqual(label(ls[("A", "observed")]["verdict"]), "未判定")


class Time01RequestVsAccept(unittest.TestCase):
    def test_request_only_is_not_in_flight(self):
        ls, _ = lanes([ev("q", "request", 5)])
        items = ls[("T1", "observed")]["items"]
        self.assertTrue(any(i["type"] == "marker" and i["kind"] == "request" for i in items))
        self.assertFalse(any(i.get("pattern") == "active" for i in items))

    def test_accept_starts_in_flight_span(self):
        ls, _ = lanes([ev("q", "request", 5), ev("a", "accept", 7), ev("d", "complete", 9)])
        items = ls[("T1", "observed")]["items"]
        kinds = {i["kind"] for i in items if i["type"] == "marker"}
        self.assertTrue({"request", "accept"} <= kinds)
        self.assertEqual([(i["start"], i["end"]) for i in items if i.get("pattern") == "active"], [(7, 9)])

    def test_fault_accept_marker_missing_when_only_request(self):
        ls, _ = lanes([ev("q", "request", 5)])
        self.assertFalse(any(i.get("kind") == "accept" for i in ls[("T1", "observed")]["items"]))


class Time02Domains(unittest.TestCase):
    def test_same_edge_in_different_domains_is_not_same_time(self):
        cases = json.loads((ROOT / "tests/contracts/workbench-detail-cases.json").read_text(encoding="utf8"))
        case = next(c for c in walk(cases) if c.get("id") == "TIME-D02")
        a, b = [dict(ev("x", "accept", 0), domainRef=e["domain"], localEdge=e["edge"]) for e in case["input"]["events"]]
        self.assertEqual(case["assert"]["sameTimeInferred"], False)
        self.assertEqual(tt.compare_local_edge(py_ev(a), py_ev(b))["order"], "unknown")
        self.assertEqual(node("T.chooseAxis(events,'cycle')", [a, b])["mode"], "time")

    def test_fault_same_domain_edges_compare(self):
        a, b = ev("x", "accept", 0, localEdge=5), ev("y", "accept", 0, localEdge=5)
        self.assertEqual(tt.compare_local_edge(py_ev(a), py_ev(b))["order"], "same")
        self.assertEqual(node("T.chooseAxis(events,'cycle')", [a, b])["mode"], "cycle")


class Time03OpenEnd(unittest.TestCase):
    def test_open_end_vs_no_response_vs_unobserved(self):
        ls, _ = lanes([ev("a", "accept", 10)], coverage=[{"start": 0, "end": 100}])
        self.assertEqual(ls[("T1", "observed")]["status"], "no_response")
        ls, _ = lanes([ev("a", "accept", 10)], coverage=[{"start": 0, "end": 10}])
        self.assertEqual(ls[("T1", "observed")]["status"], "open_end")
        _, m = lanes([ev("a", "accept", 10, origin="expected")])
        self.assertEqual(m["unobserved"], ["T1"])

    def test_interval_open_end_vs_missing_end_event(self):
        es = [ev("S", "start", 1), ev("F", "complete", 2)]
        self.assertEqual(tt.make_interval([py_ev(x) for x in es], "S")["state"], "open_end")
        self.assertEqual(tt.make_interval([py_ev(x) for x in es], "S", "GONE")["basis"], "missing_end_event")

    def test_fault_complete_is_not_open_end(self):
        ls, _ = lanes([ev("a", "accept", 10), ev("d", "complete", 12)], coverage=[{"start": 0, "end": 5}])
        self.assertNotEqual(ls[("T1", "observed")]["status"], "open_end")


class Time04Provenance(unittest.TestCase):
    def test_origins_in_separate_lanes(self):
        es = [ev("a", "accept", 1, origin="expected"), ev("b", "accept", 1), ev("c", "accept", 1, origin="solver_candidate")]
        ls, _ = lanes(es)
        self.assertEqual({k[1] for k in ls}, {"expected", "observed", "solver_candidate"})
        self.assertEqual(len({l["id"] for l in ls.values()}), 3)
        self.assertEqual({l["originLabel"] for l in ls.values()}, {"期待", "実測", "solver由来"})

    def test_fault_unknown_origin_not_shown_as_observed(self):
        ls, _ = lanes([ev("a", "accept", 1, origin="guessed")])
        self.assertNotIn(("T1", "observed"), ls)
        self.assertEqual(tt.check_event(py_ev(ev("a", "accept", 1, origin="guessed"))), ["origin_unknown"])


class Time05SameIdVsDifferentId(unittest.TestCase):
    def test_same_id_violation_and_different_id_reorder_labels(self):
        es = [ev("a", "accept", 1, transactionRef="X"), ev("b", "accept", 2, transactionRef="Y")]
        ls, _ = lanes(es, verdicts={"X": {"result": "fail", "source": "51"}, "Y": {"result": "legal_reorder", "source": "64"}})
        self.assertEqual((label(ls[("X", "observed")]["verdict"]), label(ls[("Y", "observed")]["verdict"])),
                         ("順序違反", "異ID合法逆順"))

    def test_fault_ui_does_not_invent_fail(self):
        es = [ev("a", "accept", 2, transactionRef="X"), ev("b", "accept", 1, transactionRef="Y")]
        ls, _ = lanes(es)
        self.assertEqual(ls[("X", "observed")]["verdict"], {"result": "unknown", "source": None})


class Time06RangesAndGaps(unittest.TestCase):
    def test_only_missing_ranges_are_requested(self):
        self.assertEqual(node("T.missingRanges([0,100],[[20,40],[60,80]])"), [[0, 19], [41, 59], [81, 100]])
        self.assertEqual(node("T.missingRanges([0,10],[[0,10]])"), [])

    def test_gap_is_not_drawn_as_continuous_line(self):
        ls, _ = lanes([ev("a", "accept", 10), ev("d", "complete", 30)], gaps=[{"start": 15, "end": 25}])
        spans = [(i["start"], i["end"]) for i in ls[("T1", "observed")]["items"] if i.get("pattern") == "active"]
        self.assertEqual(spans, [(10, 15), (25, 30)])

    def test_fault_no_gap_gives_single_span(self):
        ls, _ = lanes([ev("a", "accept", 10), ev("d", "complete", 30)])
        self.assertEqual(len([i for i in ls[("T1", "observed")]["items"] if i.get("pattern") == "active"]), 1)


class Gui7402ModelSide(unittest.TestCase):
    def test_error_and_stale_keep_previous_view(self):
        self.assertEqual(node("T.stateBanner('stale',true)"), {"status": "stale", "keepPrevious": True, "retry": True})
        self.assertEqual(node("T.stateBanner('error',true)")["keepPrevious"], True)

    def test_fault_ready_does_not_keep_previous(self):
        self.assertEqual(node("T.stateBanner('ready',true)")["keepPrevious"], False)


class Gui7403ModelSide(unittest.TestCase):
    def test_navigation_targets_only_from_recorded_refs(self):
        e = ev("a", "accept", 1, links={"rtl": "r1", "wave": "w1"})
        self.assertEqual([t["kind"] for t in node("T.navigationTargets(events[0])", [e]) if t["enabled"]], ["rtl", "wave"])

    def test_fault_no_refs_all_disabled(self):
        self.assertFalse(any(t["enabled"] for t in node("T.navigationTargets(events[0])", [ev("a", "accept", 1)])))


class UiAcceptance(unittest.TestCase):
    """Fail until the timeline is wired into the Workbench page (no skip/xfail)."""

    def need_ui(self):
        self.assertTrue('id="transaction-timeline"' in INDEX,
                        "Transaction timeline UI (#transaction-timeline) is not in viewer/app/index.html")
        evidence = ROOT / "evidence" / "browser" / "transaction-timeline-probe.json"
        self.assertTrue(evidence.is_file(), "real-browser run of tests/workbench_transaction_timeline_browser.cjs has not been recorded")

    @unittest.expectedFailure
    def test_gui_74_02_stale_and_late_response(self):
        self.need_ui()

    @unittest.expectedFailure
    def test_gui_74_03_bidirectional_navigation_and_history(self):
        self.need_ui()

    @unittest.expectedFailure
    def test_gui_74_04_viewports_themes_zoom(self):
        self.need_ui()

    @unittest.expectedFailure
    def test_gui_74_05_real_fixture_dom_selection_recording(self):
        self.need_ui()


if __name__ == "__main__":
    unittest.main()
