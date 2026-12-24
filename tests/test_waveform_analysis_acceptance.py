"""#423: docs/61 acceptance (V61-AT-01..05, WAVE-D01..D06) on isolated fixtures.

Expected values are written by hand from the docs/61 text (7, 9.2, 9.3, 9.5) and
tests/contracts/verification-evidence-oracles.json; they are not copied from product output.
Items the product cannot do yet fail on purpose; nothing is skipped or xfailed.
Passing here is not acceptance: independent review is still required (docs/11 section 5, docs/35).
"""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evidence
import model_loader
import wave_model as wm
import waveform
import waveform_analysis
from source_index import open_source

CASES = json.loads((ROOT / "tests/contracts/verification-domain-detail-cases.json").read_text("utf-8"))["cases"]
ORACLES = json.loads((ROOT / "tests/contracts/verification-evidence-oracles.json").read_text("utf-8"))["cases"]
DIGEST = "sha256:" + "b" * 64
UNIT_PS = {"ps": 1, "ns": 1000}

# clk(!) rises at 5, falls then rises again at 10; d(") is X at start, 1010 at 5. $dumpoff at 12, $dumpon at 20.
VCD = """$timescale 1 ns $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 4 " d $end
$var wire 1 # never $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
bx "
$end
#5
1!
b1010 "
#10
0!
1!
#12
$dumpoff
x!
bx "
$end
#20
$dumpon
b1 "
$end
#25
"""


def build(tmp, text=VCD):
    path = Path(tmp) / "run.vcd"
    path.write_bytes(text.encode("ascii"))
    db = Path(tmp) / "wave.sqlite"
    waveform.build(open_source(path), db)
    return db


def window(db, sid, start, end):
    return waveform.query(db, signals=[sid], start=start, end=end)["signals"][0]


def artifact(**kw):
    base = {"artifactRef": "wave/a.vcd", "runId": "run1", "format": "vcd", "tickUnit": "1ns",
            "sourceDigest": DIGEST, "signalTableRef": "wave/a.signals", "coveredRanges": [{"start": 0, "end": 100}]}
    return dict(base, **kw)


def ev(tick, bits, signal="s1", **kw):
    return {"signalId": signal, "tick": tick, "value": {"kind": "logic", "bits": bits}, **kw}


def ref_ps(tick, unit):
    return tick * UNIT_PS[unit]


class ContractIds(unittest.TestCase):
    def test_contract_lists_every_wave_id_unrun(self):
        ids = {c["id"]: c for c in CASES}
        for n in range(1, 7):
            self.assertEqual(ids[f"WAVE-D0{n}"]["status"], "not_run")


class WaveD01(unittest.TestCase):
    def test_contract_oracle_equal_time(self):
        case = next(c for c in ORACLES if c["id"] == "WAVE-D01")
        a, b = case["input"]["a"], case["input"]["b"]
        expected = ref_ps(int(a["tick"]), a["unit"]) == ref_ps(int(b["tick"]), b["unit"])
        self.assertEqual(expected, case["expected"]["equalAbsoluteTime"])
        got = (wm.ticks_to_femtoseconds(int(a["tick"]), "1" + a["unit"])
               == wm.ticks_to_femtoseconds(int(b["tick"]), "1" + b["unit"]))
        self.assertEqual(got, expected)

    def test_fault_off_by_one_tick_is_not_equal(self):
        self.assertNotEqual(wm.ticks_to_femtoseconds(1, "1ns"), wm.ticks_to_femtoseconds(999, "1ps"))
        self.assertEqual(wm.convert_tick(1001, "1ps", "1ns"), Fraction(1001, 1000))
        self.assertEqual(wm.convert_tick(3, "10ps", "1ps"), 30)


class WaveD02(unittest.TestCase):
    def test_x_and_unobserved_differ_from_zero_in_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = build(tmp)
            d_at_0 = window(db, 2, 0, 0)["changes"]
            self.assertEqual(d_at_0, [(0, "x")])
            clk_at_0 = window(db, 1, 0, 0)["changes"]
            self.assertEqual(clk_at_0, [(0, "0")])
            never = window(db, 3, 0, 25)
            self.assertIsNone(never["initial"])
            self.assertEqual([c for c in never["changes"] if c[1] is not None], [])

    def test_fault_x_value_is_never_accepted_as_zero_in_model(self):
        for bits in ("X", "Z"):
            self.assertNotEqual(wm.check_event(ev(0, bits))["value"], ev(0, "0")["value"])
        with self.assertRaises(ValueError):
            wm.check_value({"kind": "logic", "bits": "2"})


class WaveD03(unittest.TestCase):
    def test_gap_is_unknown_not_previous_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = build(tmp)
            w = window(db, 1, 13, 19)
            self.assertIsNone(w["initial"])
            self.assertEqual(w["changes"], [])
            self.assertIsNone(window(db, 1, 21, 24)["initial"])

    def test_model_gap_fault_pair(self):
        a = artifact(coveredRanges=[{"start": 0, "end": 10}, {"start": 20, "end": 30}])
        events = [ev(2, "1")]
        self.assertEqual(wm.value_at(a, events, "s1", 9)["value"]["bits"], "1")
        for tick in (10, 15, 20, 25):
            self.assertEqual(wm.value_at(a, events, "s1", tick)["state"], "unknown", tick)


class WaveD04(unittest.TestCase):
    def test_window_start_gets_prior_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = build(tmp)
            w = window(db, 1, 7, 9)
            self.assertEqual((w["initial"], w["changes"]), ("1", []))
            w = window(db, 2, 6, 6)
            self.assertEqual((w["initial"], w["changes"]), ("1010", []))

    def test_fault_window_before_first_event_has_no_prior(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = build(tmp)
            self.assertIsNone(window(db, 1, 0, 0)["initial"])
        got = wm.value_at(artifact(), [ev(50, "1")], "s1", 40)
        self.assertEqual(got["state"], "unknown")


class WaveD05(unittest.TestCase):
    def test_same_tick_changes_keep_order_without_region(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = build(tmp)
            result = waveform.query(db, signals=[1], start=10, end=10)
            lane = result["signals"][0]
            self.assertEqual(lane["changes"], [(10, "0"), (10, "1")])
            self.assertNotIn("region", lane)
            self.assertNotIn("region", result)

    def test_model_does_not_invent_region(self):
        events = [ev(7, "0", sequenceWithinTick=0), ev(7, "1", sequenceWithinTick=1)]
        got = wm.value_at(artifact(), events, "s1", 7)
        self.assertEqual(got["value"]["bits"], "1")
        self.assertNotIn("region", got)
        self.assertNotIn("region", wm.check_event(ev(7, "0")))


class WaveD06(unittest.TestCase):
    def test_async_clocks_same_cycle_number_are_different_times(self):
        # clkA period 10 ns (1ns ticks), clkB period 7 ns (1ps ticks, 7000 per cycle).
        a = [wm.ticks_to_femtoseconds(10 * n, "1ns") for n in range(1, 6)]
        b = [wm.ticks_to_femtoseconds(7000 * n, "1ps") for n in range(1, 6)]
        self.assertEqual([x == y for x, y in zip(a, b)], [False] * 5)
        self.assertEqual((a[0], b[0]), (10 * 10**6, 7 * 10**6))

    def test_fault_clocks_coincide_only_at_lcm(self):
        a = {wm.ticks_to_femtoseconds(10 * n, "1ns") for n in range(1, 8)}
        b = {wm.ticks_to_femtoseconds(7000 * n, "1ps") for n in range(1, 11)}
        self.assertEqual(sorted(a & b), [70 * 10**6])


class WaveD06Product(unittest.TestCase):
    """clka: 10 ns period (1ns ticks). d: sampled in a 1ps-tick domain, changes at the 7 ns period of clkb."""
    CLK = artifact(tickUnit="1ns")
    DATA = artifact(tickUnit="1ps")
    EVENTS = [dict(signalId=s, tick=t, value=v) for s, t, v in [
        ("clka", 0, "0"), ("clka", 10, "1"), ("clka", 15, "0"), ("clka", 20, "1"),
        ("d", 0, "0"), ("d", 7000, "1"), ("d", 14000, "0")]]

    def sample(self, tick, **kw):
        args = dict(mode="pre", covered_ranges=[(0, 100000)], clock_signal="clka", edge="rise",
                    clock_ranges=[(0, 100)])
        return waveform_analysis.evaluate_at_edge(
            self.EVENTS, kw.pop("clock", self.CLK), kw.pop("data", self.DATA), "d", tick, **dict(args, **kw))

    def test_edge_maps_by_absolute_time_not_cycle_number(self):
        first = self.sample(10)
        self.assertEqual((first["status"], first["correspondence"], first["value"]), ("known", "absolute-time", "1"))
        second = self.sample(20)
        self.assertEqual((second["status"], second["value"]), ("known", "0"))

    def test_fault_cycle_number_equality_is_not_used(self):
        # cycle 1 of the 7 ns domain is tick 7000; clka cycle 1 (10 ns) must not be mapped there.
        self.assertEqual(waveform_analysis.correspond(10, "1ns", "1ps")["tick"], 10000)
        self.assertNotEqual(waveform_analysis.correspond(10, "1ns", "1ps")["tick"], 7000)
        self.assertEqual(self.sample(12)["reason"], "no-clock-edge")
        self.assertEqual(self.sample(15)["reason"], "clock-edge-direction-mismatch")

    def test_fault_unaligned_domains_are_unknown(self):
        got = self.sample(10, data=artifact(tickUnit="3ps"))
        self.assertEqual((got["status"], got["reason"]), ("unknown", "not-aligned-to-target-tick"))

    def test_fault_other_run_is_not_mixed(self):
        got = self.sample(10, data=artifact(tickUnit="1ps", runId="run2"))
        self.assertEqual(got["reason"], "artifact-mismatch")


class FixtureCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(ROOT / "examples/sync_fifo", Path(temp.name) / "project")
        content = b"CP-01: test fixture only\n"
        (self.root / "verif/result.log").write_bytes(content)
        log = dict(schemaVersion=1, kind="Artifact", id="ART-LOG", title="Fixture log", revision=1,
                   lifecycle="draft", owner="fixture", artifactKind="log", path="verif/result.log",
                   contentHash=hashlib.sha256(content).hexdigest(), profiles=["default"])
        (self.root / ".sael/artifacts/ART-LOG.json").write_text(json.dumps(log), "utf8")
        self.m = model_loader.load(self.root)
        self.result = dict(patternId="VP-FIFO-003-01", checkpointId="CP-01", artifactId="ART-LOG",
                           reason="Temporary fixture", status="fail")
        self.run = dict(kind="EvidenceRun", schemaVersion=1, id="EV-01", revision=1, runId="run-001",
                        title="Test", owner="fixture", lifecycle="draft", profileId="default",
                        tool=dict(name="fixture", version="1.0"), seed=1,
                        startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z",
                        provenance="imported", artifacts=["ART-LOG"], results=[self.result],
                        inputs=dict(evidence.input_digests(self.m), commandDigest="0" * 64))

    def state(self, run=None):
        run = run or self.run
        self.m.by_kind["EvidenceRun"] = [run]
        evidence.evaluate(self.m)
        return self.m.runs[run["id"]], self.m.execution["REQ-FIFO-003-A"]


class V61AT01(unittest.TestCase):
    def test_vcd_fixture_matches_hand_written_oracle(self):
        oracle = {  # (signal id, start, end): (initial, changes)
            (1, 0, 25): (None, [(0, "0"), (5, "1"), (10, "0"), (10, "1"), (12, None), (20, None)]),
            (2, 0, 25): (None, [(0, "x"), (5, "1010"), (12, None), (20, None), (20, "1")]),
            (2, 6, 11): ("1010", []),
        }
        with tempfile.TemporaryDirectory() as tmp:
            db = build(tmp)
            self.assertEqual(waveform.query(db)["meta"]["scale"], "1ns")
            for (sid, start, end), (initial, changes) in oracle.items():
                w = window(db, sid, start, end)
                self.assertEqual((w["initial"], w["changes"]), (initial, changes), (sid, start, end))

    def test_fault_mutated_fixture_differs_from_oracle(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = build(tmp, VCD.replace("b1010", "b1011"))
            self.assertNotEqual(window(db, 2, 6, 11)["initial"], "1010")


class V61AT02(unittest.TestCase):
    def test_missing_unknown_and_zero_are_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = build(tmp)
            got = (window(db, 1, 1, 1)["initial"], window(db, 2, 1, 1)["initial"], window(db, 3, 1, 1)["initial"])
            self.assertEqual(got, ("0", "x", None))
            self.assertIsNone(window(db, 1, 14, 14)["initial"])

    def test_mismatch_between_expected_and_measured_is_reported(self):
        self.assertTrue(hasattr(wm, "compare_expected"), "no expected-vs-measured comparison exists yet")
        got = wm.compare_expected({"s1": {"tick": 5, "bits": "1"}}, artifact(), [ev(5, "0")])
        self.assertEqual(got["s1"]["state"], "mismatch")

    def test_expected_comparison_match_and_undecided_cases(self):
        exp = {"s1": {"tick": 5, "bits": "1"}}
        self.assertEqual(wm.compare_expected(exp, artifact(), [ev(5, "1")])["s1"]["state"], "match")
        self.assertEqual(wm.compare_expected(exp, artifact(), [ev(5, "X")])["s1"]["state"], "unknown")
        self.assertEqual(wm.compare_expected(exp, artifact(), [ev(5, "11")])["s1"]["reason"], "width-differs")
        self.assertEqual(wm.compare_expected(exp, artifact(), [ev(9, "1")])["s1"]["reason"], "no-prior-value")
        gap = artifact(coveredRanges=[{"start": 0, "end": 4}, {"start": 8, "end": 20}])
        self.assertEqual(wm.compare_expected(exp, gap, [ev(2, "1")])["s1"]["reason"], "dump-gap")


class V61AT03(unittest.TestCase):
    def test_unknown_quality_and_unbound_signals_do_not_navigate(self):
        b = {"waveSignalId": "s1", "instancePath": "top.clk", "declaredRange": None, "type": "logic",
             "quality": "unknown", "rtlSignalRef": "rtl/fifo.sv#clk"}
        self.assertIsNone(wm.rtl_for_signal([b], "s1"))
        self.assertEqual(wm.signals_for_rtl([b], "rtl/fifo.sv#clk"), [])
        self.assertIsNone(wm.rtl_for_signal([], "s1"))
        unbound = {k: v for k, v in b.items() if k != "rtlSignalRef"}
        self.assertIsNone(wm.rtl_for_signal([dict(unbound, quality="exact")], "s1"))

    def test_bidirectional_navigation_between_wave_signal_and_rtl_source(self):
        for name in ("signals_for_rtl", "rtl_for_signal"):
            self.assertTrue(hasattr(wm, name), f"wave_model.{name} does not exist yet")
        binding = {"waveSignalId": "s1", "instancePath": "top.clk", "declaredRange": None, "type": "logic",
                   "quality": "exact", "rtlSignalRef": "rtl/fifo.sv#clk"}
        self.assertEqual(wm.rtl_for_signal([binding], "s1"), "rtl/fifo.sv#clk")
        self.assertEqual(wm.signals_for_rtl([binding], "rtl/fifo.sv#clk"), ["s1"])
        self.assertEqual(wm.signals_for_rtl([binding], "rtl/fifo.sv#other"), [])


class V61AT04(FixtureCase):
    def test_current_run_counts_and_other_profile_run_does_not(self):
        self.assertEqual(self.state(), ("current", "fail"))
        status, execution = self.state(dict(self.run, profileId="other"))
        self.assertEqual(execution, "not_run")
        self.assertNotEqual(status, "current")

    def test_run_with_other_snapshot_inputs_is_stale(self):
        stale = dict(self.run, inputs=dict(self.run["inputs"], rtlDigest="f" * 64))
        status, execution = self.state(stale)
        self.assertEqual(status, "stale")
        self.assertEqual(execution, "stale")


class V61AT05(FixtureCase):
    def test_demo_run_is_not_counted(self):
        status, execution = self.state(dict(self.run, provenance="synthetic"))
        self.assertEqual(status, "demo")
        self.assertEqual(execution, "not_run")

    def test_imported_run_without_results_stays_not_run(self):
        self.assertEqual(self.state(dict(self.run, results=[]))[1], "not_run")
        self.assertEqual(self.state()[1], "fail")


if __name__ == "__main__":
    unittest.main()
