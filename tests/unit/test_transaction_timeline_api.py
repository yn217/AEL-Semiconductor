"""#473 docs/74 6.2: version-pinned windowed read view, route/OpenAPI/viewer wiring. Unknown is never a verdict."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import transaction_timeline as tt

S = dict(snapshot="s1", profile="p")


def rec(i, kind, t, **kw):
    base = dict(kind="TimelineEvent", id=i, transactionRef="T1", instanceRef="u0", channelRef="wr", domainRef="clk",
                eventKind=kind, origin="observed", localEdge=t,
                absoluteTime=dict(tick=t, unit="ps", base="run1"), **S)
    return dict(base, **kw)


def view(records, axis="time", start=0, end=100):
    return tt.read_view("s1", "p", records, axis, start, end)


class Window(unittest.TestCase):
    RECORDS = [rec("a", "accept", 10), rec("d", "complete", 20),
               rec("b", "accept", 500, transactionRef="T2"), rec("e", "complete", 520, transactionRef="T2")]

    def test_reused_index_matches_fresh_windows_and_search(self):
        index = tt.TimelineIndex("s1", "p", self.RECORDS, "time")
        for start, end in [(0, 15), (16, 19), (400, 600), (21, 499)]:
            self.assertEqual(tt.read_view("s1", "p", [], "time", start, end, index=index),
                             view(self.RECORDS, start=start, end=end))
        self.assertEqual(tt.search_view("s1", "p", [], "time", "T1", index=index),
                         tt.search_view("s1", "p", self.RECORDS, "time", "T1"))
        with self.assertRaises(ValueError):
            tt.read_view("s2", "p", [], "time", 0, 10, index=index)
        with self.assertRaises(ValueError):
            tt.search_view("s1", "p", [], "cycle", "T1", index=index)

    def test_only_lanes_overlapping_the_window_are_returned(self):
        v = view(self.RECORDS, end=100)
        self.assertEqual((v["status"], [e["id"] for e in v["events"]]), ("ok", ["a", "d"]))
        self.assertEqual(v["extent"], [10, 520])
        self.assertEqual([e["id"] for e in view(self.RECORDS, start=400, end=600)["events"]], ["b", "e"])

    def test_lane_straddling_the_window_edge_is_returned_whole(self):
        v = view(self.RECORDS, start=15, end=18)
        self.assertEqual([e["id"] for e in v["events"]], ["a", "d"])

    def test_window_boundaries_are_inclusive_and_empty_window_is_ok(self):
        self.assertEqual([e["id"] for e in view(self.RECORDS, start=20, end=20)["events"]], ["a", "d"])
        self.assertEqual([e["id"] for e in view(self.RECORDS, start=21, end=499)["events"]], [])
        self.assertEqual(view(self.RECORDS, start=21, end=499)["status"], "ok")

    def test_cycle_axis_uses_local_edge(self):
        v = view([rec("a", "accept", 3, absoluteTime=dict(tick=900, unit="ps", base="r"))], axis="cycle", end=10)
        self.assertEqual(v["extent"], [3, 3])

    def test_view_annotations_are_kept_and_json_serializable(self):
        v = view([rec("a", "accept", 1, links=dict(rtl="R1", wave="W1"))])
        self.assertEqual(v["events"][0]["links"], dict(rtl="R1", wave="W1"))
        self.assertEqual(v["events"][0]["channelRef"], "wr")
        json.dumps(v)


class GapsAndCoverage(unittest.TestCase):
    def test_gaps_and_coverage_overlapping_the_window_are_returned_not_bridged(self):
        recs = [rec("a", "accept", 10),
                dict(kind="TimelineGap", id="g1", axis="time", start=15, end=25, **S),
                dict(kind="TimelineGap", id="g2", axis="time", start=300, end=400, **S),
                dict(kind="TimelineCoverage", id="c1", axis="time", start=0, end=50, **S)]
        v = view(recs)
        self.assertEqual([(g["id"], g["start"], g["end"]) for g in v["gaps"]], [("g1", 15, 25)])
        self.assertEqual([c["id"] for c in v["coverage"]], ["c1"])

    def test_other_axis_stale_or_malformed_gaps_are_ignored(self):
        recs = [rec("a", "accept", 10),
                dict(kind="TimelineGap", id="g1", axis="cycle", start=15, end=25, **S),
                dict(kind="TimelineGap", id="g2", axis="time", start=15, end=25, snapshot="s0", profile="p"),
                dict(kind="TimelineGap", id="g3", axis="time", start=25, end=15, **S),
                dict(kind="TimelineGap", id="g4", axis="time", start=True, end=25, **S)]
        self.assertEqual(view(recs)["gaps"], [])


class UnknownNotGuessed(unittest.TestCase):
    def test_no_records_is_unknown_not_empty_ok(self):
        for recs in ([], None, [None, "x", dict(kind="Other")], [dict(kind="TimelineGap", axis="time", start=0, end=1, **S)]):
            v = view(recs)
            self.assertEqual((v["status"], v["events"]), ("unknown", []))

    def test_no_order_verdict_is_supplied(self):
        v = view([rec("a", "accept", 5, transactionRef="X"), rec("b", "accept", 2, transactionRef="Y")])
        self.assertEqual(v["verdicts"], {})
        self.assertIn("unknown", v["verdictNote"])

    def test_cycle_over_several_domains_is_refused(self):
        v = view([rec("a", "accept", 1), rec("b", "accept", 1, domainRef="clk2")], axis="cycle")
        self.assertEqual((v["status"], v["reason"], v["events"]), ("unknown", "multi_domain_cycle_refused", []))

    def test_cycle_over_instances_with_same_domain_name_is_refused(self):
        v = view([rec("a", "accept", 1), rec("b", "accept", 1, instanceRef="u1")], axis="cycle")
        self.assertEqual((v["status"], v["reason"], v["events"]), ("unknown", "multi_instance_cycle_refused", []))

    def test_time_over_several_unit_or_base_is_refused(self):
        other = dict(tick=2, unit="ps", base="run2")
        v = view([rec("a", "accept", 1), rec("b", "accept", 2, absoluteTime=other)])
        self.assertEqual((v["status"], v["reason"]), ("unknown", "mixed_time_base"))
        v = view([rec("a", "accept", 1), rec("b", "accept", 2, absoluteTime=dict(tick=2, unit="ns", base="run1"))])
        self.assertEqual(v["reason"], "mixed_time_base")

    def test_event_without_position_on_the_axis_is_unplaced_not_guessed(self):
        no_time = rec("n", "accept", 1)
        del no_time["absoluteTime"]
        v = view([rec("a", "accept", 1), no_time])
        self.assertEqual((v["unplaced"], [e["id"] for e in v["events"]]), (["n"], ["a"]))

    def test_invalid_events_are_excluded_with_codes_not_drawn(self):
        v = view([rec("a", "accept", 1), rec("x", "grant", 1), rec("y", "accept", 1, origin="guessed"),
                  rec("z", "accept", 1, localEdge=-1), rec("w", "accept", 1, links=dict(other="R"))])
        self.assertEqual([e["id"] for e in v["events"]], ["a"])
        self.assertEqual({e["id"]: e["reasons"] for e in v["excluded"]},
                         {"x": ["event_kind_unknown"], "y": ["origin_unknown"],
                          "z": ["local_edge_not_nonnegative_integer"], "w": ["links_invalid"]})


class VersionAndProfile(unittest.TestCase):
    def test_records_of_another_snapshot_or_profile_are_excluded_not_drawn(self):
        v = view([rec("a", "accept", 1), rec("b", "accept", 1, snapshot="s0"), rec("c", "accept", 1, profile="q")])
        self.assertEqual([e["id"] for e in v["events"]], ["a"])
        self.assertEqual({e["id"]: e["reasons"] for e in v["excluded"]},
                         {"b": ["stale_snapshot_or_profile"], "c": ["stale_snapshot_or_profile"]})
        self.assertEqual((v["snapshotId"], v["profileId"]), ("s1", "p"))

    def test_only_other_version_records_gives_ok_with_nothing_drawn(self):
        v = view([rec("b", "accept", 1, snapshot="s0")])
        self.assertEqual((v["status"], v["events"], v["extent"]), ("ok", [], None))


class BadRequest(unittest.TestCase):
    def test_invalid_axis_and_range_raise(self):
        recs = [rec("a", "accept", 1)]
        for args in (("wave", 0, 1), ("time", -1, 1), ("time", 5, 4), ("time", "0", 1), ("time", True, 1), ("time", 0, 1.5)):
            with self.assertRaises(ValueError, msg=args):
                tt.read_view("s1", "p", recs, *args)


class Search(unittest.TestCase):
    def test_exact_search_is_snapshot_scoped_and_paginated(self):
        records = [rec("a", "accept", 5), rec("b", "complete", 5000),
                   rec("old", "accept", 6, snapshot="s0"), rec("bad", "grant", 7)]
        result = tt.search_view("s1", "p", records, "time", "T1", limit=1)
        self.assertEqual((result["total"], result["items"][0]["id"]), (2, "a"))
        page = tt.search_view("s1", "p", records, "time", "T1", offset=1, limit=1)
        self.assertEqual((page["items"][0]["id"], page["items"][0]["position"]), ("b", 5000))
        self.assertEqual(tt.search_view("s1", "p", records, "time", "T")["total"], 0)

    def test_unplaced_mixed_domains_and_invalid_queries(self):
        a, b = rec("a", "accept", 1), rec("b", "accept", 2, domainRef="other")
        del b["absoluteTime"]
        result = tt.search_view("s1", "p", [a, b], "time", "b")
        self.assertIsNone(result["items"][0]["position"])
        self.assertEqual(tt.search_view("s1", "p", [a, b], "cycle", "b")["status"], "unknown")
        for args in (("time", "", 0), ("time", "a", -1), ("bad", "a", 0)):
            with self.assertRaises(ValueError):
                tt.search_view("s1", "p", [a], *args)

    def test_window_context_is_scoped_to_domain(self):
        records = [rec("a", "accept", 1), rec("b", "complete", 50, domainRef="other")]
        self.assertEqual(view(records, start=20, end=25)["events"], [])


class Wiring(unittest.TestCase):
    def test_openapi_documents_route_served_by_serve(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        op = spec["paths"]["/api/transaction-timeline/{snapshot}"]["get"]
        self.assertEqual(op["operationId"], "readTransactionTimeline")
        self.assertEqual({p["name"] for p in op["parameters"]}, {"snapshot", "axis", "from", "to"})
        self.assertTrue({"200", "400", "409"} <= set(op["responses"]))
        self.assertIn("/api/transaction-timeline/", (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8"))

    def test_app_wires_viewer_module_which_calls_the_api_with_a_window(self):
        app = (ROOT / "viewer/app/app.js").read_text(encoding="utf-8")
        self.assertIn("features/waveform/transaction-timeline.mjs", app)
        self.assertIn("setupTransactionTimeline", app)
        self.assertIn("sael:source-jump", app)
        mod = (ROOT / "viewer/features/waveform/transaction-timeline.mjs").read_text(encoding="utf-8")
        self.assertIn("/api/transaction-timeline/${asked}?axis=${state.axis}&from=${from}&to=${to}", mod)
        self.assertIn('id="transaction-timeline"', (ROOT / "viewer/app/index.html").read_text(encoding="utf-8"))

    def test_node_view_test(self):
        r = subprocess.run(["node", "--test", str(ROOT / "tests/transaction_timeline_view.test.mjs")], capture_output=True, text=True, encoding="utf8")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
