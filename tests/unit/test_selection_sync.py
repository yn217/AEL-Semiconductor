import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from selection_sync import resolve

PIN = dict(snapshotId="S1", profileId="P")
ARTS = {
    "D": dict(revisionDigest="d1", elements={"write_gate"}),
    "W": dict(revisionDigest="w1", signals={"clk": [1], "dup": [2, 3]}, timeUnit="ns", domains={"clk": "c"}),
}


def msg(artifact, digest, kind, payload, **kw):
    return dict(dict(snapshotId="S1", profileId="P", correlationToken="t",
                     artifactRef=dict(artifactId=artifact, revisionDigest=digest),
                     selectionKind=kind, selectionPayload=payload), **kw)


class SelectionSync(unittest.TestCase):
    def run_(self, m, seen=()):
        return resolve(m, PIN, ARTS, set(seen))

    def test_diagram(self):
        self.assertEqual(self.run_(msg("D", "d1", "diagram_element", dict(elementId="write_gate")))["status"], "resolved")
        self.assertEqual(self.run_(msg("D", "d1", "diagram_element", dict(elementId="x")))["status"], "missing")
        self.assertEqual(self.run_(msg("D", "old", "diagram_element", dict(elementId="write_gate")))["status"], "stale")
        self.assertEqual(self.run_(msg("Z", "d1", "diagram_element", dict(elementId="write_gate")))["status"], "missing")

    def test_wave(self):
        ok = dict(signal="clk", domain="c", unit="ns", start=2, end=5)
        self.assertEqual(self.run_(msg("W", "w1", "time_range", ok)),
                         dict(status="resolved", reason=None, signalId=1, start=2, end=5))
        self.assertEqual(self.run_(msg("W", "w1", "time_range", dict(ok, domain="other")))["reason"], "domain-mismatch")
        self.assertEqual(self.run_(msg("W", "w1", "time_range", dict(ok, unit="ps")))["reason"], "time-unit-mismatch")
        self.assertEqual(self.run_(msg("W", "w1", "time_range", dict(ok, start=9)))["status"], "unsupported")
        self.assertEqual(self.run_(msg("W", "w1", "signal_slice", dict(signal="dup", unit="ns")))["status"], "ambiguous")
        self.assertEqual(self.run_(msg("W", "w1", "signal_slice", dict(signal="nope", unit="ns")))["status"], "missing")
        self.assertEqual(self.run_(msg("W", "w0", "signal_slice", ok))["status"], "stale")

    def test_guards(self):
        m = msg("D", "d1", "diagram_element", dict(elementId="write_gate"))
        for bad in (dict(m, correlationToken=[]), dict(m, artifactRef=dict(artifactId=[], revisionDigest="d1")),
                    dict(m, selectionPayload=dict(elementId=[])),
                    msg("W", "w1", "signal_slice", dict(signal=[], unit="ns"))):
            self.assertEqual(self.run_(bad)["status"], "unsupported")
        self.assertEqual(self.run_(m, {"t"})["reason"], "loop")
        self.assertEqual(self.run_(dict(m, snapshotId="S0"))["status"], "rejected")
        self.assertEqual(self.run_(dict(m, profileId="Q"))["status"], "rejected")
        self.assertEqual(self.run_(dict(m, selectionKind="net"))["status"], "unsupported")
        self.assertEqual(self.run_("x")["status"], "unsupported")


if __name__ == "__main__":
    unittest.main()
