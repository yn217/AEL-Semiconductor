from fractions import Fraction
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import wave_model as m

DIGEST = "sha256:" + "a" * 64


def artifact(**kw):
    base = {"artifactRef": "wave/a.vcd", "runId": "run1", "format": "vcd", "tickUnit": "1ns",
            "sourceDigest": DIGEST, "signalTableRef": "wave/a.signals", "coveredRanges": [{"start": 0, "end": 100}]}
    base.update(kw)
    return base


def binding(**kw):
    base = {"waveSignalId": "s1", "instancePath": "top.clk", "declaredRange": None, "type": "logic", "quality": "exact"}
    base.update(kw)
    return base


def event(tick, bits, **kw):
    return {"signalId": "s1", "tick": tick, "value": {"kind": "logic", "bits": bits}, **kw}


def marker_record(**kw):
    base = {"markerId": "M1", "snapshotId": "snap1", "profile": "default", "instancePath": "top.clk", "tick": 5,
            "sourceAnchor": "docs/61.md#L10", "sourceDigest": DIGEST, "origin": "definition", "approval": "approved"}
    base.update(kw)
    return base


class WaveModel(unittest.TestCase):
    def rejects(self, check, obj):
        with self.assertRaises(ValueError):
            check(obj)

    def validates(self, obj):
        from jsonschema import Draft202012Validator
        return not list(Draft202012Validator(m.schema()).iter_errors(obj))

    def test_valid_records_pass_code_and_schema(self):
        for check, obj in ((m.check_artifact, artifact()),
                           (m.check_binding, binding(declaredRange={"msb": 3, "lsb": 0}, aliasGroup="g", rtlSignalRef="r")),
                           (m.check_event, event(5, "X", region="x", sequenceWithinTick=0))):
            check(obj)
            self.assertTrue(self.validates(obj))

    def test_invalid_records_fail_both(self):
        cases = [(m.check_artifact, artifact(tickUnit="2ns")), (m.check_artifact, artifact(sourceDigest="abc")),
                 (m.check_artifact, artifact(extra=1)), (m.check_binding, binding(quality="high")),
                 (m.check_binding, binding(type="enum")), (m.check_event, event(-1, "0")),
                 (m.check_event, event(1, "2")), (m.check_event, event(1, "0", sequenceWithinTick=-1))]
        for check, obj in cases:
            self.rejects(check, obj)
            self.assertFalse(self.validates(obj), obj)

    def test_missing_required(self):
        obj = artifact()
        del obj["runId"]
        self.rejects(m.check_artifact, obj)
        obj = binding()
        del obj["quality"]
        self.rejects(m.check_binding, obj)

    def test_sample_marker_keeps_identity_and_origin(self):
        marker = marker_record()
        self.assertIs(m.check_sample_marker(marker), marker)
        for bad in ({"origin": "ai"}, {"approval": "approved-by-ai"}, {"tick": -1}, {"sourceDigest": "abc"},
                    {"profile": ""}, {"extra": 1}):
            self.rejects(m.check_sample_marker, marker_record(**bad))
        missing = marker_record()
        del missing["sourceAnchor"]
        self.rejects(m.check_sample_marker, missing)

    def test_d01_1ns_equals_1000ps(self):
        self.assertEqual(m.ticks_to_femtoseconds(1, "1ns"), m.ticks_to_femtoseconds(1000, "1ps"))
        self.assertEqual(m.convert_tick(1, "1ns", "1ps"), Fraction(1000))
        self.assertEqual(m.convert_tick(1, "1ps", "1ns"), Fraction(1, 1000))

    def test_arbitrary_precision_tick(self):
        big = 10**40 + 7
        self.assertEqual(m.check_event(event(big, "1"))["tick"], big)
        self.assertEqual(m.ticks_to_femtoseconds(big, "100ps"), big * 10**5)
        self.rejects(m.check_event, event(True, "1"))
        self.rejects(m.check_event, event(1.0, "1"))

    def test_d02_x_z_distinct_from_0(self):
        for bits in ("X", "Z", "0X1Z"):
            m.check_event(event(0, bits))
        self.assertNotEqual(event(0, "X")["value"], event(0, "0")["value"])
        self.rejects(m.check_value, {"kind": "logic", "bits": ""})

    def test_real_values(self):
        m.check_value({"kind": "real", "value": "1.25"})
        self.rejects(m.check_value, {"kind": "real", "value": "abc"})
        self.rejects(m.check_value, {"kind": "enum", "value": "a"})

    def test_ranges_and_gaps(self):
        ranges = [{"start": 0, "end": 10}, {"start": 20, "end": 30}, {"start": 30, "end": 40}]
        self.assertEqual(m.gaps(ranges), [{"start": 10, "end": 20}])
        self.assertEqual(m.check_time_range({"start": 0, "end": 1}), {"start": 0, "end": 1})
        self.rejects(m.check_time_range, {"start": 3, "end": 3})
        for bad in ([{"start": 5, "end": 5}], [{"start": 0, "end": 10}, {"start": 9, "end": 12}],
                    [{"start": 20, "end": 30}, {"start": 0, "end": 10}]):
            self.rejects(m.check_ranges, bad)

    def test_d03_gap_not_filled(self):
        a = artifact(coveredRanges=[{"start": 0, "end": 10}, {"start": 20, "end": 30}])
        events = [event(2, "1")]
        self.assertEqual(m.value_at(a, events, "s1", 5)["state"], "known")
        self.assertEqual(m.value_at(a, events, "s1", 15), {"state": "unknown", "reason": "dump-gap"})
        self.assertEqual(m.value_at(a, events, "s1", 25), {"state": "unknown", "reason": "dump-gap"})
        self.assertEqual(m.value_at(a, events, "s1", 30)["reason"], "dump-gap")

    def test_d04_value_before_window(self):
        a = artifact()
        got = m.value_at(a, [event(3, "0"), event(50, "1")], "s1", 40)
        self.assertEqual((got["state"], got["tick"], got["value"]["bits"]), ("known", 3, "0"))
        self.assertEqual(m.value_at(a, [event(50, "1")], "s1", 40)["reason"], "no-prior-value")

    def test_d05_region_not_inferred(self):
        evs = [m.check_event(event(7, "0")), m.check_event(event(7, "1"))]
        self.assertTrue(all("region" not in e for e in evs))
        got = m.value_at(artifact(), [event(7, "0", sequenceWithinTick=0), event(7, "1", sequenceWithinTick=1)], "s1", 7)
        self.assertEqual(got["value"]["bits"], "1")
        self.assertNotIn("region", got)

    def test_same_tick_without_sequence_is_unknown(self):
        a = artifact()
        for evs in ([event(7, "0"), event(7, "1")], [event(7, "1"), event(7, "0")],
                    [event(7, "0", sequenceWithinTick=0), event(7, "1")],
                    [event(7, "0", sequenceWithinTick=1), event(7, "1", sequenceWithinTick=1)]):
            self.assertEqual(m.value_at(a, evs, "s1", 7), {"state": "unknown", "reason": "ambiguous-order"})
            self.assertEqual(m.value_at(a, evs, "s1", 9)["reason"], "ambiguous-order")

    def test_same_tick_order_independent_of_input_order(self):
        a = artifact()
        evs = [event(7, "1", sequenceWithinTick=1), event(7, "0", sequenceWithinTick=0)]
        self.assertEqual(m.value_at(a, evs, "s1", 7)["value"]["bits"], "1")
        same = [event(7, "1"), event(7, "1")]
        self.assertEqual(m.value_at(a, same, "s1", 7)["state"], "known")
        later = [event(7, "0"), event(7, "1"), event(8, "0")]
        self.assertEqual(m.value_at(a, later, "s1", 8)["value"]["bits"], "0")

    def test_carry_across_adjacent_ranges_only(self):
        a = artifact(coveredRanges=[{"start": 0, "end": 10}, {"start": 20, "end": 30}, {"start": 30, "end": 40}])
        evs = [event(2, "1")]
        self.assertEqual(m.value_at(a, evs, "s1", 35), {"state": "unknown", "reason": "dump-gap"})
        evs = [event(2, "1"), event(22, "0")]
        self.assertEqual(m.value_at(a, evs, "s1", 35), {"state": "unknown", "reason": "unverified-carry"})
        self.assertEqual(m.value_at(a, [event(2, "1"), event(32, "0")], "s1", 35)["tick"], 32)
        b = artifact(coveredRanges=[{"start": 0, "end": 10}, {"start": 10, "end": 20}])
        self.assertEqual(m.value_at(b, [event(2, "1")], "s1", 15), {"state": "unknown", "reason": "unverified-carry"})
        self.assertEqual(m.value_at(b, [event(12, "1")], "s1", 15)["state"], "known")

    def test_inferred_binding_is_not_confirmed_as_rtl_source(self):
        m.check_binding(binding(quality="inferred", rtlSignalRef="r"))
        self.assertIsNone(m.rtl_for_signal([binding(quality="inferred", rtlSignalRef="r")], "s1"))
        self.assertEqual(m.signals_for_rtl([binding(quality="inferred", rtlSignalRef="r")], "r"), [])
        self.assertEqual(m.rtl_for_signal([binding(quality="exact", rtlSignalRef="r")], "s1"), "r")

    def test_format_and_schema_version_differences(self):
        m.check_artifact(artifact(format="some-future-format"))
        self.assertEqual(m.value_at(artifact(format="some-future-format"), [event(2, "1")], "s1", 5),
                         {"state": "unknown", "reason": "unsupported-format"})
        self.assertEqual(m.value_at(artifact(format="vcd"), [event(2, "1")], "s1", 5)["state"], "known")
        for bad in ({"format": ""}, {"format": 1}, {"format": None}, {"schemaVersion": "2"}, {"tickUnit": "1Ns"}):
            self.rejects(m.check_artifact, artifact(**bad))
        self.rejects(m.check_event, event(1, "0", schemaVersion=2))
        self.rejects(m.check_binding, binding(profile="x"))

    def test_loader_checks_each_record_kind(self):
        from sael.source import model_loader as loader
        self.assertEqual(loader.load_wave_candidate(artifact())["runId"], "run1")
        self.assertEqual(loader.load_wave_candidate(binding())["waveSignalId"], "s1")
        self.assertEqual(loader.load_wave_candidate(event(1, "0"))["tick"], 1)
        for bad in (artifact(tickUnit="2ns"), binding(quality="high"), {"unknown": 1}):
            with self.assertRaises(ValueError):
                loader.load_wave_candidate(bad)

    def test_d06_no_cross_domain_alignment(self):
        self.assertFalse(hasattr(m, "align_domains"))


if __name__ == "__main__":
    unittest.main()
