import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from diagram_wave_mapping import map_element, sync_cursor, map_cursor_tick

EL = dict(stableId="e1", instancePath="top.u0", width=8, diagramRevision="r1")
SIGS = {
    "w1": dict(instancePath="top.u0", width=8, sourceDigest="d1", runId="A", domain="c"),
    "w2": dict(instancePath="top.u1", width=8, sourceDigest="d1", runId="A", domain="c"),
    "w3": dict(instancePath="top.u0", width=16, sourceDigest="d1", runId="A", domain="c"),
}


def m(sig, **kw):
    return dict(dict(elementId="e1", waveSignalId=sig, approved=True, diagramRevision="r1", sourceDigest="d1"), **kw)


class Mapping(unittest.TestCase):
    def test_missing_provenance_and_nonboolean_approval_never_show_values(self):
        self.assertFalse(map_element(EL, [m("w1", approved="false")], SIGS)["canShowValue"])
        signals = dict(SIGS, w1=dict(SIGS["w1"], sourceDigest=None))
        result = map_element(EL, [m("w1", sourceDigest=None)], signals)
        self.assertEqual(result["state"], "UNRESOLVED")
        self.assertEqual(result["rejected"], [("w1", "missing-provenance")])
        signals = dict(SIGS, w1=dict(SIGS["w1"], runId=None))
        self.assertFalse(map_element(EL, [m("w1")], signals)["canShowValue"])
        with self.assertRaises(ValueError):
            map_element(dict(EL, diagramRevision=None), [m("w1")], SIGS)

    def test_exact_and_candidate(self):
        r = map_element(EL, [m("w1")], SIGS)
        self.assertEqual((r["state"], r["canShowValue"], r["unmappedBits"]), ("EXACT", True, []))
        r = map_element(EL, [m("w1", approved=False)], SIGS)
        self.assertEqual((r["state"], r["canShowValue"]), ("CANDIDATE", False))

    def test_no_name_match_and_same_name_instance(self):
        self.assertEqual(map_element(EL, [], SIGS)["state"], "UNRESOLVED")
        r = map_element(EL, [m("w2")], SIGS)
        self.assertEqual((r["state"], r["rejected"]), ("UNRESOLVED", [("w2", "instance-mismatch")]))

    def test_slice_concat_partial(self):
        r = map_element(EL, [m("w3", elementBits=(3, 0), waveBits=(11, 8))], SIGS)
        self.assertEqual((r["state"], r["unmappedBits"]), ("PARTIAL", [4, 5, 6, 7]))
        r = map_element(EL, [m("w3", elementBits=(3, 0), waveBits=(3, 0)),
                             m("w1", elementBits=(7, 4), waveBits=(7, 4))], SIGS)
        self.assertEqual((r["state"], len(r["targets"])), ("EXACT", 2))

    def test_reversed_slice_preserves_bit_correspondence(self):
        r = map_element(EL, [m("w3", elementBits=(3, 0), waveBits=(8, 11))], SIGS)
        self.assertEqual(r["state"], "PARTIAL")
        self.assertEqual(r["targets"][0]["bitPairs"], [(3, 8), (2, 9), (1, 10), (0, 11)])

    def test_width_mismatch_and_stale(self):
        r = map_element(EL, [m("w3")], SIGS)
        self.assertEqual((r["state"], r["rejected"]), ("UNRESOLVED", [("w3", "bit-mismatch")]))
        self.assertEqual(map_element(EL, [m("w1", sourceDigest="old")], SIGS)["state"], "STALE")
        self.assertEqual(map_element(EL, [m("w1", diagramRevision="r0")], SIGS)["state"], "STALE")
        self.assertFalse(map_element(EL, [m("w1"), m("w1")], SIGS)["canShowValue"])
        self.assertEqual(map_element(EL, [m("w1", waveBits=(-1, 6))], SIGS)["state"], "UNRESOLVED")

    def test_cursor_sync(self):
        a = dict(runId="A", domain="c", timebase="1ns")
        self.assertEqual(sync_cursor({}, {})["reason"], "missing-cursor-context")
        self.assertEqual(sync_cursor(a, dict(a, runId=""))["reason"], "missing-cursor-context")
        self.assertTrue(sync_cursor(a, dict(a))["ok"])
        self.assertEqual(sync_cursor(a, dict(a, runId="B"))["reason"], "different-run")
        self.assertEqual(sync_cursor(a, dict(a, domain="d"))["reason"], "domain-without-sync-basis")
        b = dict(a, domain="d", timebase="10ns")
        self.assertFalse(sync_cursor(a, b, sync_basis="ref")["ok"])
        basis = dict(approved=True, evidenceId="SYNC-1", runId="A",
                     source=dict(domain="c", timebase="1ns"), target=dict(domain="d", timebase="10ns"),
                     sourceTick=20, targetTick=3)
        self.assertEqual(map_cursor_tick(a, b, 25, basis),
                         dict(ok=True, reason=None, numerator=7, denominator=2, onSampleTick=False))
        self.assertFalse(map_cursor_tick(a, b, 25, dict(basis, runId="B"))["ok"])


if __name__ == "__main__":
    unittest.main()
