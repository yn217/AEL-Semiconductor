"""#189: Timing Chart round trip driven through the real HTTP entry (/api/v1/waveform/timing-binding)."""
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import hashlib
import json
import shutil
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import serve
import timing_binding
import waveform
from project_init import record, encode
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


class TimingBindingHttp(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        tmp = Path(self.tmp.name)
        project = tmp / "project"
        shutil.copytree(ROOT / "examples/sync_fifo", project)
        path = project / "verif/run.vcd"
        path.write_text(VCD, encoding="ascii")
        artifact = record("Artifact", "ART-WAVE", artifactKind="log", path="verif/run.vcd",
                          profiles=["default"], contentHash=hashlib.sha256(path.read_bytes()).hexdigest())
        (project / ".sael/ART-WAVE.json").write_bytes(encode(artifact))
        self.state = serve.State(SimpleNamespace(project=project, task_cache=tmp / "jobs.sqlite"))
        self.model = self.state.refresh()
        (tmp / "ref.vcd").write_text(VCD, encoding="ascii")
        waveform.build(open_source(tmp / "ref.vcd"), tmp / "ref.sqlite")
        meta, _ = timing_binding.load(tmp / "ref.sqlite")

        class Handler(serve.Handler):
            def log_message(self, *_args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.state, self.server.project = self.state, project
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.binding = dict(
            timingId="T1", sourceRevision="r2", contentHash="c2", waveHash=meta["hash"], runId="RUN-1",
            profileId=self.model.profile, provenance="simulation", timeUnit="1ns",
            clockDomains={"core": dict(period=10, origin=0, timeUnit="1ns"),
                          "slow": dict(period=40, origin=0, timeUnit="1ns")},
            signals=[dict(signalId="S-DATA", displayName="data", wavePath="top.data", width=4, domainId="core",
                          valueEncoding="binary"),
                     dict(signalId="S-SLOW", displayName="slow", wavePath="top.data", width=4, domainId="slow",
                          valueEncoding="binary"),
                     dict(signalId="S-CLK", displayName="clk", wavePath="top.clk", width=1, domainId="core",
                          valueEncoding="binary")],
            events=[])
        self.request = dict(timingId="T1", revision="r2", contentHash="c2", signalIds=["S-DATA", "S-CLK"],
                            domainId="core", cycleStart=1, cycleEnd=2)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.tmp.cleanup()

    def post(self, body, path="/api/v1/waveform/timing-binding"):
        headers = {"X-SAEL-Session": self.state.token, "Content-Type": "application/json",
                   "Origin": self.base, "X-SAEL-Confirm": "yes"}
        req = Request(self.base + path, data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            with urlopen(req, timeout=10) as response:
                return response.status, json.load(response)
        except HTTPError as error:
            return error.code, json.load(error)

    def call(self, **fields):
        body = dict(snapshotId=self.model.snapshot_id, artifactId="ART-WAVE", binding=self.binding, **fields)
        deadline = time.monotonic() + 10
        while True:
            status, result = self.post(body)
            if result.get("state") != "running":
                return status, result
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.05)

    def get_window(self, signal_ids, start, end):
        query = f"?signals={','.join(map(str, signal_ids))}&start={start}&end={end}"
        req = Request(f"{self.base}/api/v1/waveform/{self.model.snapshot_id}/ART-WAVE{query}",
                      headers={"X-SAEL-Session": self.state.token})
        with urlopen(req, timeout=10) as response:
            return json.load(response)

    def test_roundtrip_through_the_api_into_the_waveform_window(self):
        status, result = self.call(request=self.request)
        self.assertEqual((status, result["state"], result["status"]), (200, "ready", "ok"))
        self.assertEqual((result["start"], result["end"]), ("10", "20"))
        ids = [s["waveSignalId"] for s in result["signals"]]
        window = self.get_window(ids, result["start"], result["end"])
        self.assertEqual(window["signals"][0]["changes"], [["10", "1010"], ["20", "1"]])
        versioned = dict(waveSignalId=ids[0], tick="20", domainId="core", timingId="T1",
                         revision="r2", contentHash="c2")
        status, back = self.call(reverse=versioned)
        self.assertEqual((status, back["status"], back["signalId"], back["cycle"], back["exact"]),
                         (200, "ok", "S-DATA", 2, True))
        _, off = self.call(reverse=dict(versioned, tick="15"))
        self.assertEqual((off["cycle"], off["exact"]), (1, False))
        self.assertEqual(self.call(reverse=dict(versioned, revision='old'))[1]['status'], 'versionMismatch')
        stale = dict(snapshotId='old', artifactId='ART-WAVE', binding=self.binding, reverse=versioned)
        self.assertEqual(self.post(stale)[1]['reason'], 'snapshot')

    def test_stale_and_unmappable_selections_are_refused(self):
        original_profile = self.binding['profileId']
        self.binding['profileId'] = 'other-profile'
        self.assertEqual(self.call(request=self.request)[1],
                         dict(state='ready', status='versionMismatch', reason='profile'))
        self.binding['profileId'] = original_profile
        for change, expected in ((dict(revision="r1"), "versionMismatch"), (dict(contentHash="x"), "versionMismatch"),
                                 (dict(timingId="T2"), "versionMismatch"), (dict(domainId="slow"), "domainOrSignalMismatch"),
                                 (dict(domainId="none"), "unsupported"), (dict(signalIds=["S-NONE"]), "missing"),
                                 (dict(cycleEnd=3), "outOfRange"), (dict(cycleStart=3, cycleEnd=1), "invalidRequest")):
            with self.subTest(change):
                status, result = self.call(request={**self.request, **change})
                self.assertEqual((status, result["status"]), (200, expected))
                self.assertNotIn("signals", result if expected != "ok" else {})
        self.binding["waveHash"] = "other"
        self.assertEqual(self.call(request=self.request)[1]["status"], "versionMismatch")
        self.assertEqual(self.call(reverse=dict(waveSignalId=1, tick="0", domainId="core", timingId="T1",
                                                revision="r2", contentHash="c2"))[1]["status"],
                         "versionMismatch")

    def test_malformed_bodies_and_unknown_artifacts_are_rejected(self):
        good = dict(snapshotId=self.model.snapshot_id, artifactId="ART-WAVE", binding=self.binding,
                    request=self.request)
        self.assertEqual(self.post({**good, "extra": 1})[0], 400)
        self.assertEqual(self.post({k: v for k, v in good.items() if k != "binding"})[0], 400)
        self.assertEqual(self.post({**good, "binding": []})[0], 400)
        self.assertEqual(self.post({**good, "artifactId": "ART-NOPE"})[0], 404)
        self.assertEqual(self.call(reverse=dict(waveSignalId=1, tick=20, domainId="core", timingId="T1",
                                                revision="r2", contentHash="c2"))[0], 400)
        self.assertEqual(self.call(reverse=dict(waveSignalId=1, tick="20", domainId="core"))[0], 400)
        self.assertEqual(self.call(request={**self.request, "signalIds": [{}]})[0], 400)
        self.binding["clockDomains"] = []
        self.assertEqual(self.call(request=self.request)[0], 400)

    def test_unpinned_and_non_roundtrippable_selections_are_refused(self):
        version = dict(timingId='T1', revision='r2', contentHash='c2')
        status, selected = self.call(request=self.request)
        self.assertEqual(status, 200)
        sid = selected['signals'][0]['waveSignalId']
        reverse = dict(version, waveSignalId=sid, tick='21', domainId='core')
        self.assertEqual(self.call(reverse=reverse)[1]['status'], 'outOfRange')
        self.binding['signals'].append(dict(self.binding['signals'][0], signalId='S-ALIAS'))
        self.assertEqual(self.call(request=self.request)[1]['status'], 'domainOrSignalMismatch')
        self.assertEqual(self.call(reverse=dict(reverse, tick='20'))[1]['status'], 'domainOrSignalMismatch')
        del self.binding['timingId']
        request = dict(self.request)
        del request['timingId']
        self.assertEqual(self.call(request=request)[1]['status'], 'invalidRequest')


if __name__ == "__main__":
    unittest.main()
