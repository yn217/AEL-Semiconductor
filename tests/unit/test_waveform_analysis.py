"""61章 9.2 索引と取得 (waveform.py) と 9.3 時点評価 (waveform_analysis.py) の契約試験。"""
from pathlib import Path
from contextlib import closing
import sqlite3
import sys
import unittest
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import waveform
import waveform_analysis as wa
from source_index import open_source

HEADER = """$timescale 10 ps $end
$scope module top $end
$var wire 1 ! clk $end
$scope module sub $end
$var wire 4 " data $end
$upscope $end
$var wire 4 " alias $end
$upscope $end
$enddefinitions $end
"""
BODY = "$dumpvars\n0!\nbx \"\n$end\n#5\n1!\nb1010 \"\n#10\n0!\n"


def build(tmp, text, cancel=None):
    path = Path(tmp) / "run.vcd"
    path.write_bytes(text.encode("ascii"))
    db = Path(tmp) / "wave.sqlite"
    waveform.build(open_source(path), db, cancel)
    return db


class IndexTests(unittest.TestCase):
    def test_header_hierarchy_alias_and_timescale(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + BODY)
            result = waveform.query(db)
            self.assertEqual(result["meta"]["scale"], "10ps")
            self.assertEqual([s["name"] for s in result["signals"]],
                             ["top.clk", "top.sub.data", "top.alias"])
            with closing(sqlite3.connect(db)) as conn:
                codes = [r[0] for r in conn.execute("SELECT code FROM signals ORDER BY id")]
            self.assertEqual(codes[1], codes[2])

    def test_missing_timescale_is_unknown_not_assumed(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER.split("\n", 1)[1] + BODY)
            self.assertEqual(waveform.query(db)["meta"]["scale"], "unknown")

    def test_window_returns_prior_value_and_in_range_changes(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + BODY)
            w = waveform.query(db, signals=[1], start=6, end=10)["signals"][0]
            self.assertEqual(w["initial"], "1")
            self.assertEqual(w["changes"], [(10, "0")])
            at_change = waveform.query(db, signals=[1], start=5, end=5)["signals"][0]
            self.assertEqual(at_change["initial"], "0")
            self.assertEqual(at_change["changes"], [(5, "1")])

    def test_half_open_window_excludes_change_at_end(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + BODY)
            w = waveform.query(db, signals=[1], start=6, end=10, half_open=True)["signals"][0]
            self.assertEqual((w["initial"], w["changes"]), ("1", []))
            w = waveform.query(db, signals=[1], start=5, end=11, half_open=True)["signals"][0]
            self.assertEqual((w["initial"], w["changes"]), ("0", [(5, "1"), (10, "0")]))
            w = waveform.query(db, signals=[1], start=0, end=5, half_open=True)["signals"][0]
            self.assertEqual(w["changes"], [(0, "0")])
            empty = waveform.query(db, signals=[1], start=5, end=5, half_open=True)["signals"][0]
            self.assertEqual((empty["initial"], empty["changes"]), ("0", []))
            closed = waveform.query(db, signals=[1], start=6, end=10)["signals"][0]
            self.assertEqual(closed["changes"], [(10, "0")])

    def test_unobserved_differs_from_no_event(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + BODY)
            quiet = waveform.query(db, signals=[1], start=6, end=9)["signals"][0]
            self.assertEqual((quiet["initial"], quiet["changes"]), ("1", []))
            before = waveform.query(db, signals=[1], start=0, end=0)["signals"][0]
            self.assertIsNone(before["initial"])
            self.assertEqual(before["changes"], [(0, "0")])

    def test_never_initialized_signal_is_unknown(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + "#5\n1!\n#10\n")
            w = waveform.query(db, signals=[2], start=0, end=10)["signals"][0]
            self.assertIsNone(w["initial"])
            self.assertEqual(w["changes"], [])

    def test_string_value_is_kept_raw(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + "$dumpvars\n0!\n$end\n#3\nsIDLE \"\n#5\n1!\n")
            w = waveform.query(db, signals=[2], start=0, end=5)["signals"][0]
            self.assertEqual(w["changes"], [(3, "s:IDLE")])

    def test_dump_off_is_gap_and_marker_is_reported(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + BODY + "#12\n$dumpoff\nx!\n$end\n#20\n$dumpon\n$end\n#25\n")
            w = waveform.query(db, signals=[1], start=13, end=19)["signals"][0]
            self.assertIsNone(w["initial"])
            self.assertEqual(w["changes"], [])
            edge = waveform.query(db, signals=[1], start=10, end=25)["signals"][0]
            self.assertEqual(edge["changes"], [(10, "0"), (12, None), (20, None)])

    def test_after_record_end_is_unobserved_not_quiet(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + BODY)
            after = waveform.query(db, signals=[1], start=11, end=20)
            self.assertEqual(after["recordEnd"], 10)
            w = after["signals"][0]
            self.assertEqual((w["initial"], w["changes"], w["unobservedFrom"]), (None, [], 11))
            straddle = waveform.query(db, signals=[1], start=5, end=20)["signals"][0]
            self.assertEqual((straddle["initial"], straddle["changes"], straddle["unobservedFrom"]),
                             ("0", [(5, "1"), (10, "0")], 11))

    def test_record_end_boundary_follows_window_rule(self):
        with TemporaryDirectory() as tmp:
            db = build(tmp, HEADER + BODY)
            closed = waveform.query(db, signals=[1], start=0, end=11)["signals"][0]
            self.assertEqual(closed["unobservedFrom"], 11)
            half = waveform.query(db, signals=[1], start=0, end=11, half_open=True)["signals"][0]
            self.assertIsNone(half["unobservedFrom"])
            observed = waveform.query(db, signals=[1], start=0, end=10)["signals"][0]
            self.assertIsNone(observed["unobservedFrom"])


class LimitTests(unittest.TestCase):
    def test_fsdb_is_not_parsed_directly(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "run.fsdb"
            path.write_bytes(b"FSDB\x00\x01binary")
            with self.assertRaises(Exception):
                waveform.build(open_source(path), Path(tmp) / "wave.sqlite")
            self.assertFalse((Path(tmp) / "wave.sqlite").exists())

    def test_malformed_input_is_rejected_without_publishing(self):
        cases = {
            "unordered time": HEADER + "#10\n1!\n#5\n",
            "unknown id": HEADER + "#1\n1?\n",
            "no enddefinitions": "$timescale 1 ns $end\n",
            "bad scope": "$scope module $end\n",
            "bad vector": HEADER + "#1\nb12 \"\n",
            "time overflow": HEADER + "#" + "9" * (waveform.TIME_DIGITS + 1) + "\n",
        }
        for label, text in cases.items():
            with self.subTest(label), TemporaryDirectory() as tmp:
                with self.assertRaises(ValueError):
                    build(tmp, text)
                self.assertFalse((Path(tmp) / "wave.sqlite").exists())

    def test_input_limits(self):
        with patch.object(waveform, "MAX_SIGNALS", 2), TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                build(tmp, HEADER + BODY)
        with patch.object(waveform, "MAX_TOKEN_LINE", 16), TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                build(tmp, HEADER + BODY)

    def test_cancel_and_window_argument_bounds(self):
        with TemporaryDirectory() as tmp:
            cancel = Event()
            cancel.set()
            with self.assertRaises(waveform.Canceled):
                build(tmp, HEADER + BODY, cancel)
            self.assertFalse((Path(tmp) / "wave.sqlite").exists())
            db = build(tmp, HEADER + BODY)
            for kwargs in (dict(signals=[1], start=5, end=4), dict(signals=[1], start=-1, end=3),
                           dict(signals=[1, 1]), dict(signals=list(range(1, 34)))):
                with self.assertRaises(ValueError):
                    waveform.query(db, **kwargs)
            with self.assertRaises(ValueError):
                waveform.query(db, signals=[99], start=0, end=1)


COV = [(0, 100)]
EV = [
    {"signalId": "d", "tick": 10, "value": "x"},
    {"signalId": "d", "tick": 20, "value": "0", "sequenceWithinTick": 0},
    {"signalId": "d", "tick": 20, "value": "1", "sequenceWithinTick": 1},
    {"signalId": "z", "tick": 5, "value": "z"},
    {"signalId": "r", "tick": 30, "value": "1", "region": "active"},
    {"signalId": "c", "tick": 0, "value": "0"},
    {"signalId": "c", "tick": 1, "value": "1"},
    {"signalId": "c", "tick": 20, "value": "0"},
    {"signalId": "c", "tick": 40, "value": "1"},
    {"signalId": "c", "tick": 50, "value": "0", "sequenceWithinTick": 0},
    {"signalId": "c", "tick": 50, "value": "1", "sequenceWithinTick": 1},
    {"signalId": "c", "tick": 60, "value": "x"},
    {"signalId": "c", "tick": 70, "value": "1"},
]


def ev(sig, tick, mode, cov=COV, **kw):
    return wa.evaluate(EV, sig, tick, mode=mode, covered_ranges=cov, **kw)


class Evaluate(unittest.TestCase):
    def test_xz_preserved(self):
        self.assertEqual(ev("d", 15, "post")["value"], "x")
        self.assertEqual(ev("z", 50, "post")["value"], "z")

    def test_pre_and_post_same_tick_keep_order_without_region(self):
        pre, post = ev("d", 20, "pre"), ev("d", 20, "post")
        self.assertEqual(pre["value"], "x")
        self.assertEqual(post["value"], "1")
        self.assertEqual([c["value"] for c in post["changesAtTick"]], ["0", "1"])
        self.assertFalse(post["regionInferred"])
        self.assertTrue(all(c["region"] is None for c in post["changesAtTick"]))

    def test_region_not_inferred(self):
        self.assertEqual(ev("d", 20, "region", region="active")["reason"], "region-not-evidenced")
        self.assertEqual(ev("d", 20, "region")["reason"], "region-not-specified")
        self.assertEqual(ev("r", 30, "region", region="active")["value"], "1")
        self.assertEqual(ev("r", 30, "region", region="nba")["status"], "unknown")

    def test_boundaries(self):
        self.assertEqual(ev("d", 0, "pre")["reason"], "no-prior-observation")
        self.assertEqual(ev("d", 5, "post")["reason"], "uninitialized")
        self.assertEqual(ev("d", 10, "pre")["reason"], "uninitialized")

    def test_dump_gap_not_filled(self):
        cov = [(0, 30), (60, 100)]
        self.assertEqual(ev("d", 40, "post", cov)["reason"], "dump-gap")
        self.assertEqual(ev("d", 60, "post", cov)["reason"], "uninitialized")

    def test_invalid_mode(self):
        with self.assertRaises(ValueError):
            ev("d", 1, "bogus")


class Correspond(unittest.TestCase):
    def test_ns_ps_equal(self):
        self.assertEqual(wa.convert_tick(1, "1ns", "1ps"), 1000)
        self.assertEqual(wa.convert_tick(1000, "1ps", "1ns"), 1)

    def test_non_aligned_unknown(self):
        self.assertIsNone(wa.convert_tick(1, "1ps", "1ns"))
        self.assertEqual(wa.correspond(1, "1ps", "1ns")["status"], "unknown")

    SRC = {"artifactRef": "clk", "runId": "r1", "sourceDigest": "sha256:1", "profile": "p1", "snapshot": "s1"}
    TGT = {**SRC, "artifactRef": "data"}

    def link(self, to, frm=1, **kw):
        base = {"from": frm, "to": to, "evidence": "ref", "fromArtifact": "clk", "toArtifact": "data",
                "version": {k: self.SRC[k] for k in wa.VERSION_KEYS}}
        return {**base, **kw}

    def corr(self, links, tick=1, unit_a="1ps", unit_b="1ns"):
        return wa.correspond(tick, unit_a, unit_b, causal_links=links, source=self.SRC, target=self.TGT)

    def test_causal_link(self):
        r = self.corr([self.link(7)])
        self.assertEqual((r["tick"], r["basis"]), (7, "causal-link"))

    def test_causal_links_need_artifacts(self):
        with self.assertRaises(ValueError):
            wa.correspond(1, "1ps", "1ns", causal_links=[self.link(7)])

    def test_link_without_domain_or_version_is_unknown(self):
        bad_links = (
            {"from": 1, "to": 7, "evidence": "x"},
            self.link(7, fromArtifact=None),
            self.link(7, toArtifact=None),
            self.link(7, version=None),
            self.link(-1), self.link(True), self.link("7"), self.link(7, evidence=""),
        )
        for bad in bad_links:
            with self.subTest(bad=bad):
                self.assertEqual(self.corr([bad])["reason"], "invalid-causal-link")

    def test_link_of_other_domain_is_not_applied(self):
        r = self.corr([self.link(9, frm=1000, toArtifact="other")], tick=1000)
        self.assertEqual((r["tick"], r["basis"]), (1, "absolute-time"))
        r = self.corr([self.link(9, fromArtifact="other")])
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(r["reason"], "not-aligned-to-target-tick")

    def test_link_with_other_version_is_unknown(self):
        for key, val in (("runId", "r2"), ("sourceDigest", "sha256:2"), ("profile", "p2"), ("snapshot", "s2")):
            version = {**self.link(7)["version"], key: val}
            with self.subTest(key=key):
                self.assertEqual(self.corr([self.link(7, version=version)])["reason"], "causal-link-version-mismatch")

    def test_conflicting_causal_links_unknown_in_any_order(self):
        a, b = self.link(7), self.link(9)
        for links in ([a, b], [b, a]):
            self.assertEqual(self.corr(links)["reason"], "conflicting-causal-links")

    def test_conflicting_links_of_other_domain_are_ignored(self):
        r = self.corr([self.link(7), self.link(9, toArtifact="other")])
        self.assertEqual((r["tick"], r["basis"]), (7, "causal-link"))

    def test_causal_link_conflicting_with_absolute_time_is_unknown(self):
        r = self.corr([self.link(7)], tick=1, unit_a="1ns", unit_b="1ps")
        self.assertEqual(r["reason"], "conflicting-correspondence")
        r = self.corr([self.link(1000)], tick=1, unit_a="1ns", unit_b="1ps")
        self.assertEqual((r["tick"], r["basis"]), (1000, "causal-link"))

    def test_unknown_tick_unit_is_unknown(self):
        self.assertEqual(wa.correspond(1, "unknown", "1ns")["reason"], "tick-unit-unknown")
        self.assertEqual(wa.correspond(1, "1ns", "unknown")["reason"], "tick-unit-unknown")
        self.assertEqual(self.corr([self.link(7)], unit_a="unknown")["reason"], "tick-unit-unknown")

    def test_invalid_inputs(self):
        for bad in ("0ns", "ns", "1 km"):
            with self.assertRaises(ValueError):
                wa.unit_fs(bad)
        with self.assertRaises(ValueError):
            wa.absolute_fs(-1, "1ns")


class Edge(unittest.TestCase):
    A = {"runId": "r1", "sourceDigest": "s", "tickUnit": "1ns"}

    def test_separate_clock_stream_with_same_signal_name(self):
        clock = [dict(signalId='c', tick=0, value='0'), dict(signalId='c', tick=5, value='1')]
        data = [dict(signalId='c', tick=0, value='X'), dict(signalId='c', tick=5, value='Z')]
        result = wa.evaluate_at_edge(data, self.A, self.A, 'c', 5, mode='post', covered_ranges=[(0, 10)],
                                     clock_signal='c', edge='rise', clock_events=clock)
        self.assertEqual((result['status'], result['value']), ('known', 'Z'))

    def edge(self, tick, edge="rise", a=None, b=None, **kw):
        kw.setdefault("covered_ranges", COV)
        return wa.evaluate_at_edge(EV, a or self.A, b or self.A, "d", tick, mode="post",
                                   clock_signal="c", edge=edge, **kw)

    def test_profile_mismatch(self):
        for key, val in (("sourceDigest", "other"), ("runId", "r2")):
            b = {**self.A, key: val}
            self.assertEqual(self.edge(1, b=b)["reason"], "artifact-mismatch")

    def test_profile_or_snapshot_mismatch_unknown(self):
        a = {**self.A, "profile": "p1", "snapshot": "s1"}
        for key, val in (("profile", "p2"), ("snapshot", "s2")):
            b = {**a, key: val}
            self.assertEqual(self.edge(40, a=a, b=b)["reason"], "artifact-mismatch")
        self.assertEqual(self.edge(40, a=a, b=dict(a))["status"], "known")

    def test_cross_unit_edge(self):
        a = {**self.A, "tickUnit": "1ns"}
        b = {**self.A, "tickUnit": "1ps"}
        r = wa.evaluate_at_edge(EV, a, b, "d", 1, mode="pre", covered_ranges=[(0, 5000)],
                                clock_signal="c", edge="rise")
        self.assertEqual(r["correspondence"], "absolute-time")
        self.assertEqual(r["tick"], 1000)
        self.assertEqual((r["status"], r["value"]), ("known", "1"))

    def test_cross_unit_not_aligned(self):
        a = {**self.A, "tickUnit": "1ps"}
        self.assertEqual(self.edge(1, a=a)["reason"], "not-aligned-to-target-tick")

    def test_real_edges_known(self):
        self.assertEqual(self.edge(40)["status"], "known")
        r = self.edge(20, "fall")
        self.assertEqual((r["status"], r["edgeTick"], r["value"]), ("known", 20, "1"))

    def test_edge_not_in_clock_evidence_unknown(self):
        for tick in (10, 30, 55):
            self.assertEqual(self.edge(tick)["reason"], "no-clock-edge")

    def test_wrong_direction_unknown(self):
        self.assertEqual(self.edge(1, "fall")["reason"], "clock-edge-direction-mismatch")
        self.assertEqual(self.edge(20, "rise")["reason"], "clock-edge-direction-mismatch")

    def test_ambiguous_x_and_gap_clock_unknown(self):
        self.assertEqual(self.edge(50)["reason"], "ambiguous-clock-edge")
        self.assertEqual(self.edge(60)["reason"], "clock-value-not-binary")
        self.assertEqual(self.edge(70)["reason"], "clock-value-not-binary")
        self.assertEqual(self.edge(0)["reason"], "clock-no-prior-observation")
        self.assertEqual(self.edge(40, clock_ranges=[(0, 30)])["reason"], "clock-dump-gap")
        for r in (self.edge(10), self.edge(60)):
            self.assertIsNone(r["value"])

    def test_unknown_tick_unit_at_edge_is_unknown(self):
        r = self.edge(40, a={**self.A, "tickUnit": "unknown"})
        self.assertEqual((r["status"], r["reason"]), ("unknown", "tick-unit-unknown"))

    def test_causal_link_scope_at_edge(self):
        a = {**self.A, "artifactRef": "clk"}
        b = {**self.A, "artifactRef": "data", "tickUnit": "1ps"}
        version = {"runId": "r1", "sourceDigest": "s", "profile": None, "snapshot": None}
        link = {"from": 1, "to": 1000, "evidence": "ref", "fromArtifact": "clk", "toArtifact": "data",
                "version": version}
        cov = [(0, 5000)]
        r = self.edge(1, a=a, b=b, causal_links=[link], covered_ranges=cov)
        self.assertEqual((r["status"], r["correspondence"], r["value"]), ("known", "causal-link", "1"))
        other = {**link, "fromArtifact": "other"}
        r = self.edge(1, a=a, b=b, causal_links=[other], covered_ranges=cov)
        self.assertEqual(r["correspondence"], "absolute-time")
        stale = {**link, "version": {**version, "profile": "p2"}}
        r = self.edge(1, a=a, b=b, causal_links=[stale], covered_ranges=cov)
        self.assertEqual((r["status"], r["reason"]), ("unknown", "causal-link-version-mismatch"))

    def test_invalid_edge(self):
        with self.assertRaises(ValueError):
            self.edge(1, "both")


class Integrity(unittest.TestCase):
    def test_malformed_ranges_rejected(self):
        for bad in ([(5, 5)], [(0, 10), (5, 20)], [(-1, 3)], [(0.5, 3)], [(20, 30), (0, 10)]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                wa.evaluate(EV, "d", 1, mode="post", covered_ranges=bad)

    def test_malformed_events_rejected(self):
        bad_events = (
            [{"signalId": "d", "tick": -1, "value": "0"}],
            [{"signalId": "d", "tick": 1}],
            [{"signalId": 3, "tick": 1, "value": "0"}],
            [{"signalId": "d", "tick": True, "value": "0"}],
            ["d"],
        )
        for bad in bad_events:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                wa.evaluate(bad, "d", 1, mode="post", covered_ranges=COV)


if __name__ == "__main__":
    unittest.main()
