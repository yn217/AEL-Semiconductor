"""Timing Chart Editor round-trip contract candidate (REM-047).

Candidate only: not an adopted protocol. A fixed, read-only mock editor stands in
for the external Timing Chart Editor. Targets carry timingId + revision +
contentHash + signalId + cycle range + clockDomain. The VCD side uses the real
`waveform` index (build/query/adjacent). Nothing here writes to the chart, and
interoperability with the real editor is not measured.

Rules under test:
- signalId links to a VCD signal only through an explicit binding; a name match
  alone is never a link.
- cycles convert to VCD ticks only through an explicit clockDomain mapping
  (origin + period); without one the range is "unmapped", never guessed.
- a target from another revision/hash is versionMismatch and links nothing.

Run: python tests/contracts/check_timing_editor_roundtrip.py
"""
import hashlib
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import waveform
from source_index import open_source
from sael.analysis import timing_binding

VCD = """$timescale 1 ns $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 4 " data $end
$upscope $end
$enddefinitions $end
#0
0!
b0000 "
#5
1!
#10
0!
b1010 "
#15
1!
#20
0!
"""


class FixedMockTimingEditor:
    """Read-only holder of one chart revision (docs/17 section 4 selection API)."""

    def __init__(self, timing_id, revision, chart):
        self.timing_id, self.revision = timing_id, revision
        self.chart = chart
        self.content_hash = hashlib.sha256(repr(chart).encode()).hexdigest()
        self._selection = []

    def getCapabilities(self):
        return {"selectRange": True, "revealRange": True, "getSelection": True,
                "write": False, "redraw": False}

    def target(self, signal_id, start, end):
        return {"timingId": self.timing_id, "revision": self.revision,
                "contentHash": self.content_hash, "signalId": signal_id,
                "cycleStart": start, "cycleEnd": end,
                "clockDomain": self.chart["signals"][signal_id]["domainId"]}

    def _resolve(self, targets):
        out = {"resolved": [], "missing": [], "versionMismatch": [], "foreignChart": []}
        for t in targets:
            if t.get("timingId") != self.timing_id:
                out["foreignChart"].append(t)
            elif (t.get("revision"), t.get("contentHash")) != (self.revision, self.content_hash):
                out["versionMismatch"].append(t)
            elif t.get("signalId") not in self.chart["signals"] or not 0 <= t["cycleStart"] <= t["cycleEnd"] < self.chart["cycles"]:
                out["missing"].append(t)
            else:
                out["resolved"].append(t)
        return out

    def selectRange(self, targets):
        result = self._resolve(targets)
        self._selection = result["resolved"]
        return result

    def revealRange(self, targets):
        return self._resolve(targets)

    def getSelection(self):
        return list(self._selection)


CHART = {
    "cycles": 4,
    "signals": {"sig-clk": {"displayName": "clk", "domainId": "clk"},
                "sig-data": {"displayName": "data", "domainId": "clk"},
                "sig-note": {"displayName": "data", "domainId": "other"}},
}
BINDING = {"sig-clk": "top.clk", "sig-data": "top.data"}
DOMAIN_MAP = {"clk": {"origin": 5, "period": 10, "vcdSignal": "top.clk"}}


def link(editor, db, target):
    """Editor target -> VCD ticks. Returns (status, detail)."""
    if editor.selectRange([target])["resolved"] != [target]:
        return "rejected", None
    path = BINDING.get(target["signalId"])
    if path is None:
        return "unbound", None
    mapping = DOMAIN_MAP.get(target["clockDomain"])
    if mapping is None:
        return "unmapped", None
    start = mapping["origin"] + target["cycleStart"] * mapping["period"]
    end = mapping["origin"] + (target["cycleEnd"] + 1) * mapping["period"] - 1
    signals = {s["name"]: s["id"] for s in waveform.query(db)["signals"]}
    sid = signals[path]
    return "linked", {"signalId": sid, "start": start, "end": end}


class TimingEditorRoundTrip(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        vcd = root / "run.vcd"
        vcd.write_text(VCD, encoding="ascii")
        self.db = root / "wave.sqlite"
        waveform.build(open_source(vcd), self.db)
        self.editor = FixedMockTimingEditor("TIM-FIFO", 1, CHART)

    def tearDown(self):
        self.tmp.cleanup()

    def test_editor_selection_uses_product_binding_in_both_directions(self):
        meta, index = timing_binding.load(self.db)
        binding = dict(timingId=self.editor.timing_id, sourceRevision=str(self.editor.revision),
                       contentHash=self.editor.content_hash, waveHash=meta['hash'],
                       profileId='fifo', provenance='simulation', timeUnit='1ns',
                       clockDomains={'clk': dict(origin=0, period=5, timeUnit='1ns'),
                                     'other': dict(origin=0, period=5, timeUnit='1ns')},
                       signals=[dict(signalId='sig-data', displayName='data', width=4,
                                     valueEncoding='binary', domainId='clk', wavePath='top.data')], events=[])
        target = self.editor.target('sig-data', 1, 2)
        self.assertEqual(self.editor.selectRange([target])['resolved'], [target])
        selected = self.editor.getSelection()[0]
        version = dict(timingId=selected['timingId'], revision=str(selected['revision']),
                       contentHash=selected['contentHash'])
        request = dict(version, signalIds=[selected['signalId']], domainId=selected['clockDomain'],
                       cycleStart=selected['cycleStart'], cycleEnd=selected['cycleEnd'])
        result = timing_binding.resolve(binding, request, meta, index)
        self.assertEqual((result['status'], result['start'], result['end']), ('ok', 5, 10))
        sid = result['signals'][0]['waveSignalId']
        back = timing_binding.reverse(binding, meta, index, sid, 10, 'clk', version)
        self.assertEqual((back['status'], back['signalId'], back['cycle'], back['exact']),
                         ('ok', 'sig-data', 2, True))
        self.assertEqual(timing_binding.resolve(binding, dict(request, revision='old'), meta, index)['status'],
                         'versionMismatch')
        self.assertEqual(timing_binding.resolve(binding, dict(request, domainId='other'), meta, index)['status'],
                         'domainOrSignalMismatch')

    def test_signal_and_cycle_range_round_trip(self):
        t = self.editor.target("sig-data", 1, 2)
        status, detail = link(self.editor, self.db, t)
        self.assertEqual((status, detail["start"], detail["end"]), ("linked", 15, 34))
        window = waveform.query(self.db, signals=[detail["signalId"]], start=detail["start"], end=detail["end"])
        self.assertEqual(window["signals"][0]["name"], "top.data")
        self.assertEqual(window["signals"][0]["initial"], "1010")
        self.assertEqual(self.editor.getSelection(), [t])
        self.assertEqual(self.editor.revealRange([t])["resolved"], [t])
        self.assertFalse(any(self.editor.getCapabilities()[k] for k in ("write", "redraw")))

    def test_name_match_is_not_a_link(self):
        t = self.editor.target("sig-note", 0, 1)
        self.assertEqual(link(self.editor, self.db, t), ("unbound", None))

    def test_cycles_without_domain_mapping_are_not_guessed(self):
        chart = {"cycles": 4, "signals": {"sig-data": {"displayName": "data", "domainId": "unmapped-domain"}}}
        editor = FixedMockTimingEditor("TIM-FIFO", 1, chart)
        t = editor.target("sig-data", 0, 1)
        self.assertEqual(link(editor, self.db, t), ("unmapped", None))

    def test_other_revision_is_rejected(self):
        old = self.editor.target("sig-data", 0, 1)
        newer = FixedMockTimingEditor("TIM-FIFO", 2, dict(CHART, cycles=4, signals=dict(CHART["signals"])))
        result = newer.selectRange([old])
        self.assertEqual(result["versionMismatch"], [old])
        self.assertEqual(result["resolved"], [])
        self.assertEqual(link(newer, self.db, old), ("rejected", None))
        edited = FixedMockTimingEditor("TIM-FIFO", 1, dict(CHART, cycles=5))
        self.assertEqual(edited.selectRange([old])["versionMismatch"], [old])
        foreign = dict(old, timingId="TIM-OTHER")
        self.assertEqual(self.editor.selectRange([foreign])["foreignChart"], [foreign])

    def test_missing_signal_or_out_of_range_cycle(self):
        for t in (dict(self.editor.target("sig-data", 0, 1), signalId="sig-gone"),
                  dict(self.editor.target("sig-data", 0, 1), cycleEnd=4)):
            self.assertEqual(self.editor.selectRange([t])["missing"], [t])
            self.assertEqual(link(self.editor, self.db, t), ("rejected", None))
        self.assertEqual(self.editor.getSelection(), [])


if __name__ == "__main__":
    unittest.main()
