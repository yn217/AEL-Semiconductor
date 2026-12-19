"""Timing Chart Editor round-trip contract candidate (REM-047, AT-028).

Candidate only: not an adopted protocol, and separate from the built-in VCD
view. A fixed, read-only mock Timing Chart Editor stands in for the external
editor. Its chart declares signal IDs, clock domains (clock signal, phase and
period in VCD ticks) and the waveform version it was drawn from. The checker
drives the real Workbench entry point (`sael.py serve` ->
/api/v1/waveform/<snapshot>/<artifact>) on an isolated copy of
examples/sync_fifo with a synthetic VCD, converts cycles to ticks only through
the declared domain, confirms the declared clock edges against the VCD, and
round-trips the selection back to cycles. Wrong versions, mixed domains,
unknown signals, unit mismatches and clock mismatches are refused instead of
being shown as a selection. Nothing writes to or redraws the chart or the VCD;
interoperability with a real editor is not measured here.

Run: python tests/contracts/check_timing_editor_roundtrip.py
"""
import copy
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from project_init import encode, record  # noqa: E402

ARTIFACT = "ART-TIMING-WAVE"
VCD_PATH = "verif/timing-contract.vcd"


def synthetic_vcd(extra_wr_en_pulse=False):
    """Two unrelated clocks: wclk rises at 5+10n, rclk rises at 7+14n (1 ns ticks)."""
    events = {}

    def put(t, text):
        events.setdefault(t, []).append(text)

    for t in range(0, 61, 5):
        put(t, ("1" if (t // 5) % 2 else "0") + "!")
    for t in range(0, 61, 7):
        put(t, ("1" if (t // 7) % 2 else "0") + "$")
    for t, value in ((0, "0"), (10, "1"), (40, "0")):
        put(t, value + '"')
    if extra_wr_en_pulse:
        put(50, '1"')
    for t, value in ((0, "0000"), (10, "0001"), (20, "0010"), (30, "0011"), (40, "0100")):
        put(t, "b%s #" % value)
    for t, value in ((0, "0"), (18, "1"), (46, "0")):
        put(t, value + "%")
    lines = ["$timescale 1 ns $end", "$scope module top $end",
             "$var wire 1 ! wclk $end", '$var wire 1 " wr_en $end', "$var wire 4 # data $end",
             "$var wire 1 $ rclk $end", "$var wire 1 % rd_en $end",
             "$upscope $end", "$enddefinitions $end"]
    for t in sorted(events):
        lines.append("#%d" % t)
        lines.extend(events[t])
    return "\n".join(lines) + "\n"


def chart_for(content_hash):
    """The chart a fixed external editor would hold for one waveform version."""
    return {
        "chartId": "TC-FIFO-WRITE", "revision": 1,
        "waveform": {"artifactId": ARTIFACT, "contentHash": content_hash},
        "timescale": "1ns",
        "domains": {
            "wclk": {"clock": "top.wclk", "phaseTicks": 5, "periodTicks": 10},
            "rclk": {"clock": "top.rclk", "phaseTicks": 7, "periodTicks": 14},
        },
        "signals": {
            "SIG-WR-EN": {"path": "top.wr_en", "domain": "wclk", "width": 1},
            "SIG-DATA": {"path": "top.data", "domain": "wclk", "width": 4},
            "SIG-RD-EN": {"path": "top.rd_en", "domain": "rclk", "width": 1},
            "SIG-GHOST": {"path": "top.ghost", "domain": "wclk", "width": 1},
        },
    }


class FixedMockTimingEditor:
    """Read-only stand-in for an external Timing Chart Editor.

    It exposes the selection API named in docs/17 section 4 (revealRange,
    selectRange, getSelection, getCapabilities) and never edits or redraws.
    """

    def __init__(self, chart):
        self._chart = copy.deepcopy(chart)
        self._digest = hashlib.sha256(json.dumps(chart, sort_keys=True).encode()).hexdigest()
        self._selection = None

    def getCapabilities(self):
        return {"selectRange": True, "revealRange": True, "getSelection": True,
                "units": ["cycle"], "write": False, "redraw": False}

    def chart(self):
        return copy.deepcopy(self._chart)

    def target(self, signal_ids, domain, first, last):
        return {"chartId": self._chart["chartId"], "revision": self._chart["revision"],
                "waveformHash": self._chart["waveform"]["contentHash"], "signalIds": list(signal_ids),
                "domain": domain, "cycles": [first, last]}

    def checkRange(self, target):
        """Validate a target against this chart without changing the selection."""
        chart = self._chart
        if (target.get("chartId"), target.get("revision"), target.get("waveformHash")) != (
                chart["chartId"], chart["revision"], chart["waveform"]["contentHash"]):
            return {"status": "versionMismatch"}
        unknown = [s for s in target["signalIds"] if s not in chart["signals"]]
        if unknown:
            return {"status": "missing", "signalIds": unknown}
        if target["domain"] not in chart["domains"] or any(
                chart["signals"][s]["domain"] != target["domain"] for s in target["signalIds"]):
            return {"status": "domainMismatch"}
        first, last = target["cycles"]
        if not 0 <= first <= last:
            return {"status": "invalidRange"}
        return {"status": "ok"}

    def selectRange(self, target):
        result = self.checkRange(target)
        if result["status"] != "ok":
            return result
        self._selection = copy.deepcopy(target)
        return {"status": "selected"}

    def revealRange(self, target):
        return self.selectRange(target)

    def getSelection(self):
        return copy.deepcopy(self._selection)

    def unchanged(self):
        return hashlib.sha256(json.dumps(self._chart, sort_keys=True).encode()).hexdigest() == self._digest


class Workbench:
    """`sael.py serve` on an isolated project copy."""

    def __init__(self, project, cache):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        self.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "sael.py"), "--project", str(project), "serve", "--port", str(port), "--no-open"],
            env=dict(os.environ, LOCALAPPDATA=str(cache), XDG_CACHE_HOME=str(cache)),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.proc.stdout.readline()
        self.base = "http://127.0.0.1:%d" % port
        deadline = time.monotonic() + 120
        while True:
            snapshot = json.loads(urlopen(self.base + "/api/snapshot", timeout=30).read())
            if "snapshotId" in snapshot:
                break
            if time.monotonic() > deadline:
                raise AssertionError("snapshot did not finish")
            time.sleep(0.2)
        self.sid, self.session = snapshot["snapshotId"], snapshot["session"]

    def wave(self, query=""):
        url = "%s/api/v1/waveform/%s/%s%s" % (self.base, self.sid, ARTIFACT, query)
        deadline = time.monotonic() + 60
        while True:
            try:
                body = json.loads(urlopen(Request(url, headers={"X-SAEL-Session": self.session}), timeout=30).read())
            except HTTPError as exc:
                return exc.code, json.loads(exc.read())
            if body.get("state") == "ready":
                return 200, body
            if body.get("state") not in ("running", "busy") or time.monotonic() > deadline:
                return 200, body
            time.sleep(0.1)

    def close(self):
        self.proc.terminate()
        self.proc.wait(timeout=30)
        self.proc.stdout.close()
        self.proc.stderr.close()


def bits(value):
    return value[1:] if value and value[0] in "bB" else value


class Adapter:
    """Candidate adapter: editor cycles <-> Workbench VCD ticks via a declared domain only."""

    def __init__(self, bench, editor):
        self.bench, self.editor = bench, editor
        status, body = bench.wave("?search=top.")
        assert status == 200, body
        self.meta = body["meta"]
        self.ids = {s["name"]: s["id"] for s in body["signals"]}

    def window(self, domain, first, last):
        d = self.editor.chart()["domains"][domain]
        start = d["phaseTicks"] + first * d["periodTicks"]
        return start, start + (last - first + 1) * d["periodTicks"] - 1

    def resolve(self, target):
        """Return sampled values per cycle for a target, or a refusal status."""
        chart = self.editor.chart()
        if target["waveformHash"] != self.meta["hash"] or chart["waveform"]["contentHash"] != self.meta["hash"]:
            return {"status": "versionMismatch"}
        if chart["timescale"] != self.meta["scale"]:
            return {"status": "unsupported", "reason": "timescale"}
        checked = self.editor.checkRange(target)
        if checked["status"] != "ok":
            return checked
        paths = [chart["signals"][s]["path"] for s in target["signalIds"]]
        missing = [s for s, p in zip(target["signalIds"], paths) if p not in self.ids]
        if missing:
            return {"status": "missing", "signalIds": missing}
        domain = chart["domains"][target["domain"]]
        first, last = target["cycles"]
        start, end = self.window(target["domain"], first, last)
        edges = [start + k * domain["periodTicks"] for k in range(last - first + 1)]
        clock = self.ids.get(domain["clock"])
        if clock is None:
            return {"status": "unsupported", "reason": "clock"}
        status, body = self.bench.wave("?signals=%d&start=%d&end=%d" % (clock, start, end))
        assert status == 200, body
        row = body["signals"][0]
        rising = [int(t) for t, v in row["changes"] if v == "1"]
        if body["truncated"] or rising[:len(edges)] != edges:
            return {"status": "clockMismatch", "observed": rising}
        query = "?signals=%s&start=%d&end=%d" % (",".join(str(self.ids[p]) for p in paths), start, end)
        status, body = self.bench.wave(query)
        assert status == 200, body
        if body["truncated"]:
            return {"status": "truncated"}
        samples = {}
        for sid, row in zip(target["signalIds"], body["signals"]):
            # Sample the value held just before each rising edge.
            values, current, changes = [], row["initial"], [(int(t), v) for t, v in row["changes"]]
            for edge in edges:
                for t, v in changes:
                    if t < edge:
                        current = v
                values.append(bits(current))
            samples[sid] = values
        # The editor selects only once every Workbench check has passed.
        picked = self.editor.selectRange(target)
        if picked["status"] != "selected":
            return picked
        return {"status": "selected", "ticks": [start, end], "samples": samples}

    def tick_to_cycle(self, domain, tick):
        d = self.editor.chart()["domains"][domain]
        if tick < d["phaseTicks"]:
            return None
        return (tick - d["phaseTicks"]) // d["periodTicks"]


class TimingEditorRoundTrip(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sael-timing-contract-"))
        self.project = shutil.copytree(ROOT / "examples/sync_fifo", self.tmp / "project",
                                       ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench", "__pycache__"))
        self.vcd = self.project / VCD_PATH
        self.register(synthetic_vcd())
        self.benches = []

    def tearDown(self):
        for bench in self.benches:
            bench.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def register(self, text):
        self.vcd.parent.mkdir(parents=True, exist_ok=True)
        self.vcd.write_text(text, encoding="ascii")
        artifact = record("Artifact", ARTIFACT, artifactKind="log", path=VCD_PATH, profiles=["default"],
                          contentHash=hashlib.sha256(self.vcd.read_bytes()).hexdigest())
        (self.project / ".sael" / (ARTIFACT + ".json")).write_bytes(encode(artifact))
        return artifact["contentHash"]

    def start(self):
        bench = Workbench(self.project, self.tmp / ("cache%d" % len(self.benches)))
        self.benches.append(bench)
        return bench

    def disk_digest(self):
        return hashlib.sha256(self.vcd.read_bytes() + (self.project / ".sael" / (ARTIFACT + ".json")).read_bytes()).hexdigest()

    def setup_pair(self, chart=None):
        bench = self.start()
        adapter = Adapter(bench, None)
        editor = FixedMockTimingEditor(chart or chart_for(adapter.meta["hash"]))
        adapter.editor = editor
        return bench, adapter, editor

    def test_cycle_selection_round_trips_through_declared_domain(self):
        before = self.disk_digest()
        bench, adapter, editor = self.setup_pair()
        self.assertEqual(adapter.meta["scale"], "1ns")
        caps = editor.getCapabilities()
        self.assertFalse(caps["write"] or caps["redraw"])
        target = editor.target(["SIG-WR-EN", "SIG-DATA"], "wclk", 0, 4)
        result = adapter.resolve(target)
        self.assertEqual(result["status"], "selected", result)
        self.assertEqual(result["ticks"], [5, 54])
        self.assertEqual(result["samples"]["SIG-WR-EN"], ["0", "1", "1", "1", "0"])
        self.assertEqual(result["samples"]["SIG-DATA"], ["0000", "0001", "0010", "0011", "0100"])
        self.assertEqual(editor.getSelection(), target)
        # Back from a Workbench tick (the wr_en rise at 10 and fall at 40) to editor cycles.
        status, body = bench.wave("?signals=%d&start=5&end=54" % adapter.ids["top.wr_en"])
        self.assertEqual(status, 200, body)
        cycles = [adapter.tick_to_cycle("wclk", int(t)) for t, _ in body["signals"][0]["changes"]]
        self.assertEqual(cycles, [0, 3])
        back = editor.target(["SIG-WR-EN"], "wclk", cycles[0] + 1, cycles[1])
        self.assertEqual(adapter.resolve(back)["samples"]["SIG-WR-EN"], ["1", "1", "1"])
        # The other domain converts only through its own declaration.
        read = adapter.resolve(editor.target(["SIG-RD-EN"], "rclk", 0, 3))
        self.assertEqual(read["status"], "selected", read)
        self.assertEqual(read["ticks"], [7, 62])
        self.assertEqual(read["samples"]["SIG-RD-EN"], ["0", "1", "1", "0"])
        self.assertTrue(editor.unchanged())
        self.assertEqual(self.disk_digest(), before)

    def test_refusals_are_not_shown_as_selection(self):
        bench, adapter, editor = self.setup_pair()
        mixed = adapter.resolve(editor.target(["SIG-WR-EN", "SIG-RD-EN"], "wclk", 0, 2))
        self.assertEqual(mixed["status"], "domainMismatch")
        ghost = adapter.resolve(editor.target(["SIG-GHOST"], "wclk", 0, 1))
        self.assertEqual(ghost["status"], "missing")
        unknown = adapter.resolve(editor.target(["SIG-NOPE"], "wclk", 0, 1))
        self.assertEqual(unknown, {"status": "missing", "signalIds": ["SIG-NOPE"]})
        old = editor.target(["SIG-WR-EN"], "wclk", 0, 1)
        old["revision"] = 0
        self.assertEqual(adapter.resolve(old)["status"], "versionMismatch")
        self.assertIsNone(editor.getSelection())
        # A declared period that disagrees with the VCD clock is refused, not converted.
        wrong = chart_for(adapter.meta["hash"])
        wrong["domains"]["wclk"]["periodTicks"] = 12
        wrong_editor = FixedMockTimingEditor(wrong)
        result = Adapter(bench, wrong_editor).resolve(wrong_editor.target(["SIG-WR-EN"], "wclk", 0, 3))
        self.assertEqual(result["status"], "clockMismatch")
        self.assertIsNone(wrong_editor.getSelection())
        # Another tick unit is unsupported rather than silently rescaled.
        units = chart_for(adapter.meta["hash"])
        units["timescale"] = "1ps"
        unit_editor = FixedMockTimingEditor(units)
        self.assertEqual(Adapter(bench, unit_editor).resolve(unit_editor.target(["SIG-WR-EN"], "wclk", 0, 1)),
                         {"status": "unsupported", "reason": "timescale"})
        self.assertIsNone(unit_editor.getSelection())

    def test_changed_waveform_rejects_chart_of_old_version(self):
        old_bench = self.start()
        old_hash = Adapter(old_bench, None).meta["hash"]
        old_bench.close()
        self.benches.remove(old_bench)
        new_hash = self.register(synthetic_vcd(extra_wr_en_pulse=True))
        self.assertNotEqual(new_hash, old_hash)
        bench = self.start()
        stale_editor = FixedMockTimingEditor(chart_for(old_hash))
        adapter = Adapter(bench, stale_editor)
        self.assertEqual(adapter.meta["hash"], new_hash)
        self.assertEqual(adapter.resolve(stale_editor.target(["SIG-WR-EN"], "wclk", 0, 5)),
                         {"status": "versionMismatch"})
        self.assertIsNone(stale_editor.getSelection())
        fresh = FixedMockTimingEditor(chart_for(new_hash))
        result = Adapter(bench, fresh).resolve(fresh.target(["SIG-WR-EN"], "wclk", 0, 5))
        self.assertEqual(result["samples"]["SIG-WR-EN"], ["0", "1", "1", "1", "0", "1"])


if __name__ == "__main__":
    unittest.main()
