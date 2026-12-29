import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import acceptance_audit as audit


class AcceptanceAuditTest(unittest.TestCase):
    def test_manual_keyboard_evidence_is_fresh_and_covers_path(self):
        actions = ["Tab to specification mapped row", "Return", "Tab to RTL mapped row", "Return",
                   "Tab to related requirement", "Return", "Tab to back", "Return"]
        observations = [dict(action=action) for action in actions]
        for i in (0, 2, 4, 6):
            observations[i].update(tabsFromPrevious=1, focusVisible=True, outlineStyle="solid")
        for i, req, line in ((1, "REQ-A", 31), (5, "REQ-B", 75), (7, "REQ-A", 31)):
            observations[i].update(requirement=req, sourceLine=line)
        observations[3]["relatedRequirements"] = ["REQ-B"]
        record = dict(case="AT-023", sourceFingerprint="current", sourceUnchanged=True,
                      snapshotId="a" * 64, observations=observations)
        self.assertEqual(audit.manual_keyboard_state("AT-023", record, "current"), "current_focused")
        self.assertEqual(audit.manual_keyboard_state("AT-023", record, "old"), "stale")
        observations[2]["focusVisible"] = False
        self.assertEqual(audit.manual_keyboard_state("AT-023", record, "current"), "invalid")
        observations[2]["focusVisible"] = True
        observations[3]["relatedRequirements"] = []
        self.assertEqual(audit.manual_keyboard_state("AT-023", record, "current"), "invalid")

    def test_web_acceptance_requires_browser_evidence(self):
        entries = audit.load_map()
        for index in range(1, 11):
            case = f"WEB-AT-{index:02}"
            self.assertIs(entries[case]["browserRequired"], True)
        with patch.object(sys, "argv", ["audit", "--run", "WEB-AT-03"]), \
             contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:
                audit.main()
        self.assertEqual(error.exception.code, 2)

    def test_browser_record_requires_case_observations_and_current_source(self):
        entry = {"recordedBrowser": "evidence/browser/compare-current.json"}
        checks = [dict(check=name, passed=True) for name in sorted(audit.COMPARE_BROWSER_CHECKS["AT-001"])]
        record = dict(passed=True, sourceUnchanged=True, sourceFingerprint="current",
                      snapshotId="a" * 64, viewport=[1280, 720], checks=checks)
        state = lambda value, fingerprint="current": audit.browser_evidence_state("AT-001", entry, value, fingerprint)
        self.assertEqual(state(record), "current_focused")
        self.assertEqual(state(record, "older"), "stale")
        self.assertEqual(state(dict(record, checks=[])), "invalid")
        self.assertEqual(state(dict(record, checks=checks[:1])), "invalid")
        self.assertEqual(state(dict(record, checks=checks + checks[:1])), "invalid")
        self.assertEqual(state(dict(record, checks=[dict(checks[0], passed=False), checks[1]])), "invalid")
        self.assertEqual(state(dict(record, snapshotId="")), "invalid")
        self.assertEqual(state(dict(record, viewport=[0, 720])), "invalid")
        self.assertEqual(audit.browser_evidence_state("AT-002", entry, record, "current"), "invalid")

    def test_focused_record_requires_current_matching_execution(self):
        focus = {'module': 'test_x.py', 'selectors': ['X.test_one']}
        entry = {'focusedUnit': focus}
        counts = dict(run=1, skipped=0, failures=0, errors=0, expectedFailures=0, unexpectedSuccesses=0)
        execution = dict(test='test_x.py', scope='focused', exitCode=0, executionComplete=True,
                         command=['python', 'unittest_evidence.py', 'test_x.py', 'X.test_one'], counts=counts)
        record = dict(sourceUnchanged=True, sourceFingerprint='a', finalSourceFingerprint='a',
                      cases={'AT-001': dict(focusedUnit=focus, acceptance='unverified', executions=[execution])})
        self.assertEqual(audit.focused_evidence_state('AT-001', entry, record, 'a'), 'current_focused')
        self.assertEqual(audit.focused_evidence_state('AT-001', entry, record, 'b'), 'stale')
        counts['skipped'] = 1
        self.assertEqual(audit.focused_evidence_state('AT-001', entry, record, 'a'), 'invalid')
        counts['skipped'] = 0
        execution['command'][-1] = 'X.test_other'
        self.assertEqual(audit.focused_evidence_state('AT-001', entry, record, 'a'), 'invalid')

    def test_report_commands_are_portable(self):
        argv = [sys.executable, str(audit.ROOT / "tests" / "browser_acceptance_compare.py"),
                "--case", "AT-003"]
        self.assertEqual(audit.portable_command(argv),
                         ["python", "tests/browser_acceptance_compare.py", "--case", "AT-003"])
        self.assertEqual(audit.portable_command(["node", str(audit.ROOT / "tests" / "example.mjs")]),
                         ["node", "tests/example.mjs"])

    def test_browser_checks_use_node(self):
        for name in ("workbench_follow_pin_browser.cjs", "waveform_values.mjs"):
            self.assertEqual(audit.command(name), ["node", str(audit.ROOT / "tests" / name)])

    def test_execution_rejects_mixed_source_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            entries = {"AT-001": {"tests": ["test_example.py"], "review": "required"}}
            with patch.object(audit, "load_map", return_value=entries), \
                 patch.object(audit, "evidence_fingerprint", side_effect=["before", "after"]), \
                 patch.object(audit.platform, "platform", return_value="test"), \
                 patch.object(audit.subprocess, "run", return_value=SimpleNamespace(returncode=0,
                     stdout='SAEL_UNITTEST_RESULT={"run":1,"skipped":0,"failures":0,"errors":0,"expectedFailures":0,"unexpectedSuccesses":0}', stderr='')), \
                 patch.object(sys, "argv", ["audit", "--run", "AT-001", "--report", str(report)]), \
                 contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(audit.main(), 1)
            data = json.loads(report.read_text(encoding="utf8"))
            self.assertFalse(data["sourceUnchanged"])
            self.assertEqual(data["finalSourceFingerprint"], "after")
            self.assertEqual(data["cases"]["AT-001"]["acceptance"], "unverified")
            self.assertEqual(data["cases"]["AT-001"]["executions"][0]["exitCode"], 0)

    def test_skipped_tests_do_not_count_as_complete_execution(self):
        counts = dict(run=1, skipped=1, failures=0, errors=0, expectedFailures=0, unexpectedSuccesses=0)
        proc = SimpleNamespace(returncode=0, stdout='SAEL_UNITTEST_RESULT=' + json.dumps(counts), stderr='')
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / 'report.json'
            entries = {'AT-001': {'tests': ['test_example.py'], 'review': 'required'}}
            with patch.object(audit, 'load_map', return_value=entries), \
                 patch.object(audit, 'evidence_fingerprint', return_value='same'), \
                 patch.object(audit.subprocess, 'run', return_value=proc), \
                 patch.object(sys, 'argv', ['audit', '--run', 'AT-001', '--report', str(report)]), \
                 contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(audit.main(), 1)
            execution = json.loads(report.read_text('utf8'))['cases']['AT-001']['executions'][0]
            self.assertFalse(execution['executionComplete'])
            self.assertEqual(execution['counts']['skipped'], 1)

    def test_fingerprint_tracks_runtime_and_contract_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sources = ["src/sael/core.py", "schemas/record.json", "api/openapi.json", "db/index.sql", "pyproject.toml"]
            with patch.object(audit, "ROOT", root):
                previous = audit.evidence_fingerprint()
                for name in sources:
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("changed", encoding="utf8")
                    current = audit.evidence_fingerprint()
                    self.assertNotEqual(previous, current, name)
                    previous = current

    def test_fingerprint_includes_api_and_scoreboard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "contracts/api").mkdir(parents=True)
            (root / "tests/rtl").mkdir(parents=True)
            api = root / "contracts/api/openapi.json"
            bench = root / "tests/rtl/bench.cpp"
            api.write_text("{}", encoding="utf8")
            bench.write_text("int a;", encoding="utf8")
            with patch.object(audit, "ROOT", root):
                first = audit.evidence_fingerprint()
                bench.write_text("int b;", encoding="utf8")
                second = audit.evidence_fingerprint()
                api.write_text('{"version":1}', encoding="utf8")
                third = audit.evidence_fingerprint()
            self.assertEqual(len({first, second, third}), 3)

    def test_fingerprint_tracks_non_sync_fixture_and_ignores_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "examples/async_fifo"
            cache = fixture / ".sael-cache"
            cache.mkdir(parents=True)
            rtl = fixture / "fifo.sv"
            rtl.write_text("module fifo; endmodule", encoding="utf8")
            with patch.object(audit, "ROOT", root):
                first = audit.evidence_fingerprint()
                (cache / "index.json").write_text("{}", encoding="utf8")
                self.assertEqual(first, audit.evidence_fingerprint())
                rtl.write_text("module changed; endmodule", encoding="utf8")
                self.assertNotEqual(first, audit.evidence_fingerprint())

    def test_fingerprint_tracks_supported_source_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "examples/project"
            fixture.mkdir(parents=True)
            with patch.object(audit, "ROOT", root):
                previous = audit.evidence_fingerprint()
                for suffix in (".markdown", ".v", ".vh", ".vcd", ".svg", ".sdc", ".pdf", ".docx"):
                    (fixture / ("source" + suffix)).write_bytes(b"source")
                    current = audit.evidence_fingerprint()
                    self.assertNotEqual(previous, current, suffix)
                    previous = current


if __name__ == "__main__":
    unittest.main()
