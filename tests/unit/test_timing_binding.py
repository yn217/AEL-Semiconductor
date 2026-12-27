from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import timing_binding
import waveform
from source_index import open_source

VCD = """$timescale 1 ns $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 4 " data $end
$upscope $end
$enddefinitions $end
#0
0!
b0 "
#5
1!
#10
0!
b1010 "
#20
b1 "
"""


class TimingBindingTests(unittest.TestCase):
    def test_versioned_reverse_and_ambiguous_or_wrong_width_signals(self):
        version = dict(timingId='T1', revision='r2', contentHash='c2')
        sid = next(sid for sid, name, _ in self.signals if name == 'top.data')
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, self.signals, sid, 20, 'core', version)
                         ['status'], 'ok')
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, self.signals, sid, 20, 'core',
                         dict(version, revision='old'))['status'], 'versionMismatch')
        self.binding['signals'][0]['width'] = 8
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, self.signals, sid, 20, 'core', version)
                         ['status'], 'domainOrSignalMismatch')
        self.binding['signals'].append(dict(self.binding['signals'][1]))
        self.assertEqual(timing_binding.resolve(self.binding, self.request, self.meta, self.signals)['status'],
                         'invalidRequest')

    def test_reverse_refuses_unit_ambiguous_wave_path_and_out_of_range_tick(self):
        version = dict(timingId='T1', revision='r2', contentHash='c2')
        sid = next(sid for sid, name, _ in self.signals if name == 'top.data')
        self.binding['clockDomains']['core']['timeUnit'] = '1ps'
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, self.signals, sid, 20, 'core', version)
                         ['reason'], 'timeUnit')
        self.binding['clockDomains']['core']['timeUnit'] = '1ns'
        duplicated = self.signals + [(99, 'top.data', 4)]
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, duplicated, sid, 20, 'core', version)
                         ['status'], 'domainOrSignalMismatch')
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, self.signals, sid, 21, 'core', version)
                         ['status'], 'outOfRange')

    def test_nonzero_phase_is_refused_as_unsupported(self):
        version = dict(timingId="T1", revision="r2", contentHash="c2")
        sid = next(sid for sid, name, _ in self.signals if name == 'top.data')
        self.binding["clockDomains"]["core"]["phase"] = 0
        self.assertEqual(self.resolve()["status"], "ok")
        self.binding["clockDomains"]["core"]["phase"] = 1
        self.assertEqual(self.resolve(), dict(status="unsupported", reason="phase", domainId="core"))
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, self.signals, sid, 20, "core", version)
                         ["reason"], "phase")

    def test_roundtrip_leaves_wave_index_and_chart_unchanged(self):
        version = dict(timingId="T1", revision="r2", contentHash="c2")
        sid = next(sid for sid, name, _ in self.signals if name == 'top.data')
        paths = [self.db.parent / "run.vcd", self.db]
        before_files, before_binding = [p.read_bytes() for p in paths], repr(self.binding)
        self.assertEqual(self.resolve()["status"], "ok")
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, self.signals, sid, 20, "core", version)
                         ["status"], "ok")
        self.assertEqual([p.read_bytes() for p in paths], before_files)
        self.assertEqual(repr(self.binding), before_binding)

    def setUp(self):
        self.tmp = TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "run.vcd").write_text(VCD, encoding="ascii")
        self.db = root / "wave.sqlite"
        waveform.build(open_source(root / "run.vcd"), self.db)
        self.meta, self.signals = timing_binding.load(self.db)
        self.binding = dict(
            timingId="T1", sourceRevision="r2", contentHash="c2", waveHash=self.meta["hash"], runId="RUN-1",
            clockDomains={"core": dict(period=10, origin=0, timeUnit="1ns"),
                          "slow": dict(period=40, origin=0, timeUnit="1ns")},
            signals=[dict(signalId="S-DATA", wavePath="top.data", width=4, domainId="core"),
                     dict(signalId="S-SLOW", wavePath="top.data", width=4, domainId="slow"),
                     dict(signalId="S-CLK", wavePath="top.clk", width=1, domainId="core")])
        self.request = dict(timingId="T1", revision="r2", contentHash="c2", signalIds=["S-DATA", "S-CLK"],
                            domainId="core", cycleStart=1, cycleEnd=2)

    def tearDown(self):
        self.tmp.cleanup()

    def resolve(self, **change):
        return timing_binding.resolve(self.binding, {**self.request, **change}, self.meta, self.signals)

    def test_roundtrip_feeds_the_real_window_query(self):
        result = self.resolve()
        self.assertEqual((result["status"], result["start"], result["end"]), ("ok", 10, 20))
        ids = [s["waveSignalId"] for s in result["signals"]]
        window = waveform.query(self.db, signals=ids, start=result["start"], end=result["end"])
        self.assertEqual(window["signals"][0]["changes"], [(10, "1010"), (20, "1")])
        version = dict(timingId="T1", revision="r2", contentHash="c2")
        back = timing_binding.reverse(self.binding, self.meta, self.signals, ids[0], 20, "core", version)
        self.assertEqual(back, dict(status="ok", signalId="S-DATA", cycle=2, exact=True, domainId="core"))
        off = timing_binding.reverse(self.binding, self.meta, self.signals, ids[0], 15, "core", version)
        self.assertEqual((off["cycle"], off["exact"]), (1, False))

    def test_stale_versions_are_rejected(self):
        for change in (dict(revision="r1"), dict(contentHash="old"), dict(timingId="T2")):
            self.assertEqual(self.resolve(**change)["status"], "versionMismatch")
        self.binding["waveHash"] = "other"
        self.assertEqual(self.resolve()["status"], "versionMismatch")
        version = dict(timingId="T1", revision="r2", contentHash="c2")
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, self.signals, 1, 0, "core", version)["status"],
                         "versionMismatch")
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, self.signals, 1, 0, "core",
                         dict(version, contentHash="old"))["reason"], "chart")

    def test_domain_and_signal_mismatches_are_not_guessed(self):
        version = dict(timingId="T1", revision="r2", contentHash="c2")
        self.assertEqual(self.resolve(domainId="slow")["status"], "domainOrSignalMismatch")
        self.assertEqual(self.resolve(domainId="unknown")["status"], "unsupported")
        self.assertEqual(self.resolve(signalIds=["S-NONE"])["status"], "missing")
        data = self.binding["signals"][0]
        data["width"] = 8
        self.assertEqual(self.resolve()["status"], "domainOrSignalMismatch")
        data["width"], data["wavePath"] = 4, "top.absent"
        self.assertEqual(self.resolve()["status"], "missing")
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, self.signals, 1, 0, "slow", version)["status"],
                         "domainOrSignalMismatch")

    def test_chart_period_must_match_binding_period(self):
        self.assertEqual(self.resolve(period=10)["status"], "ok")
        self.assertEqual(self.resolve(period=20), dict(status="unsupported", reason="period", domainId="core"))

    def test_time_unit_and_range_checks(self):
        self.binding["clockDomains"]["core"]["timeUnit"] = "1ps"
        self.assertEqual(self.resolve()["reason"], "timeUnit")
        self.binding["clockDomains"]["core"]["timeUnit"] = "1ns"
        self.assertEqual(self.resolve(cycleEnd=3)["status"], "outOfRange")
        self.assertEqual(self.resolve(cycleStart=3, cycleEnd=1)["status"], "invalidRequest")
        self.assertEqual(self.resolve(signalIds=[])["status"], "invalidRequest")
        self.assertEqual(self.resolve(signalIds=["S-DATA", "S-DATA"])["status"], "invalidRequest")
        version = dict(timingId="T1", revision="r2", contentHash="c2")
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, self.signals, 2, 5, "core", version)["status"],
                         "ok")
        self.binding["clockDomains"]["core"]["origin"] = 10
        self.assertEqual(timing_binding.reverse(self.binding, self.meta, self.signals, 2, 5, "core", version)["status"],
                         "outOfRange")


if __name__ == "__main__":
    unittest.main()
