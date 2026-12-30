"""#63 / PRD-012 (AT-011/025): the CLI diagnostics are deterministic and need no network or LLM. The real CLI is run in
subprocesses on copies of the real fixture, twice each, with every socket connect and name lookup made to fail and recorded;
stdout, stderr and the exit code must be identical between runs, with nothing sent anywhere and no source file touched."""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

BLOCKER = '''
import os, socket
_log = os.environ["SAEL_NET_LOG"]
def _deny(*args, **kwargs):
    with open(_log, "a", encoding="utf-8") as stream:
        stream.write(repr(args)[:200] + "\\n")
    raise OSError("network access is blocked by the test")
socket.socket.connect = _deny
socket.socket.connect_ex = _deny
socket.create_connection = _deny
socket.getaddrinfo = _deny
socket.gethostbyname = _deny
socket.gethostbyname_ex = _deny
socket.socket.sendto = _deny
'''

COMMANDS = (["check"], ["check", "--strict"], ["check", "--strict", "--verify-repeatability"],
            ["coverage"], ["evidence", "inputs"])


def head_commit():
    try:
        done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    except OSError:
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def build_report(cases, environ):
    commit = environ.get("GITHUB_SHA") or head_commit()
    return dict(issue=63, parentIssue=21, requirements=["PRD-012"], acceptance=["AT-011", "AT-025"], commit=commit,
                commitSource="GITHUB_SHA" if environ.get("GITHUB_SHA") else "git HEAD",
                checkoutCommit=head_commit(), ciCommit=environ.get("GITHUB_SHA") or None,
                platform=platform.platform(), python=platform.python_version(), network="blocked by sitecustomize",
                reproduce="python -m unittest discover -s tests/acceptance -p test_offline_cli_reproducible.py -v",
                passCriteria="stdout, stderr and exit code identical across two runs with hash seeds 0 and 12345; "
                             "no network attempt; no source file changed; the drifted fixture reports differently",
                result="pass", cases=cases)


def sources(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and p.relative_to(root).parts[0] in ("specs", "rtl", "verif")}


class OfflineCli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        (self.tmp / "guard").mkdir()
        (self.tmp / "guard" / "sitecustomize.py").write_text(BLOCKER, encoding="utf-8")
        self.log = self.tmp / "network.log"
        self.env = dict(os.environ, PYTHONPATH=str(self.tmp / "guard"), SAEL_NET_LOG=str(self.log), LOCALAPPDATA=str(self.tmp / "local"),
                        PYTHONHASHSEED=os.environ.get("PYTHONHASHSEED", "random"), OPENAI_API_KEY="", ANTHROPIC_API_KEY="")
        (self.tmp / "local").mkdir()

    def fixture(self, name, drift=False):
        project = self.tmp / name
        shutil.copytree(ROOT / "examples" / "sync_fifo", project, ignore=shutil.ignore_patterns(".sael-cache"))
        if drift:                                                                       # the spec changed after the anchors were recorded
            spec = project / "specs" / "fifo.md"
            spec.write_text(spec.read_text(encoding="utf-8").replace("Full", "Fully", 1), encoding="utf-8")
        return project

    def run_cli(self, project, args, seed="0"):
        env = dict(self.env, PYTHONHASHSEED=seed)
        done = subprocess.run([sys.executable, str(ROOT / "sael.py"), "--project", str(project), *args], capture_output=True,
                              text=True, encoding="utf-8", timeout=180, env=env, cwd=self.tmp)
        return done.returncode, done.stdout, done.stderr

    def test_unlinked_requirement_is_blocking_without_network(self):
        project = self.fixture('unlinked')
        (project / '.sael/traces/TR-RTL-003-A.json').unlink()
        before = sources(project)
        first = self.run_cli(project, ['--format', 'json', 'check', '--strict'], '0')
        second = self.run_cli(project, ['--format', 'json', 'check', '--strict'], '12345')
        self.assertEqual(first, second)
        self.assertNotEqual(first[0], 0)
        diagnostics = json.loads(first[1])['diagnostics']
        self.assertTrue(any(d['ruleId'] == 'TRC-001' and d['entityId'] == 'REQ-FIFO-003-A'
                            and d['blocking'] for d in diagnostics))
        self.assertEqual(sources(project), before)
        self.assertFalse(self.log.exists(), 'network access was attempted')
        if destination := os.environ.get('SAEL_OFFLINE_UNLINK_REPORT'):
            report = dict(issue=21, acceptance=['AT-011', 'AT-025'], commit=head_commit(),
                          platform=platform.platform(), python=platform.python_version(),
                          command='python -m unittest discover -s tests/acceptance -p test_offline_cli_reproducible.py -k unlinked_requirement -v',
                          fixture='sync_fifo minus TR-RTL-003-A', network='blocked and monitored',
                          hashSeeds=['0', '12345'], exitCodes=[first[0], second[0]],
                          stdoutSha256=[hashlib.sha256(r[1].encode()).hexdigest() for r in (first, second)],
                          stderrSha256=[hashlib.sha256(r[2].encode()).hexdigest() for r in (first, second)],
                          blockingRule='TRC-001', entity='REQ-FIFO-003-A', sourcesUnchanged=True,
                          networkAttempts=0, independentReview='pending')
            Path(destination).write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf8')

    def test_check_formats_and_strict_exit_codes(self):
        for missing in (False, True):
            project = self.fixture('format-missing' if missing else 'format-clean')
            if missing:
                (project / '.sael/traces/TR-RTL-003-A.json').unlink()
            before = sources(project)
            for strict in (False, True):
                options = ['--strict'] if strict else []
                for fmt in ('text', 'json'):
                    with self.subTest(missing=missing, strict=strict, format=fmt):
                        args = ['--format', fmt, 'check', *options]
                        first = self.run_cli(project, args, '0')
                        second = self.run_cli(project, args, '12345')
                        self.assertEqual(first, second)
                        self.assertEqual(first[2], '')
                        if missing:
                            self.assertNotEqual(first[0], 0)
                            self.assertIn('TRC-001', first[1])
                            self.assertIn('REQ-FIFO-003-A', first[1])
                        elif fmt == 'json':
                            result = json.loads(first[1])
                            if strict:
                                # The intact demo still has unapproved links.
                                self.assertGreater(result['summary']['blocking'], 0)
                                self.assertNotEqual(first[0], 0)
                            else:
                                self.assertEqual(result['summary']['blocking'], 0)
                                self.assertEqual(first[0], 0)
                        self.assertTrue(first[1].strip())
            self.assertEqual(sources(project), before)
        self.assertFalse(self.log.exists(), 'network access was attempted')

    def test_the_same_fixture_gives_identical_output_and_exit_codes_twice_with_the_network_blocked(self):
        outputs = {}
        cases = []
        for name, drift in (("clean", False), ("drifted", True)):
            project = self.fixture(name, drift)
            before = sources(project)
            for args in COMMANDS:
                first, second = self.run_cli(project, args, "0"), self.run_cli(project, args, "12345")   # fixed, different hash seeds
                self.assertEqual(first, second, name + " " + " ".join(args))
                self.assertTrue(first[1].strip(), "no diagnostics were printed: " + " ".join(args))
                outputs[name, tuple(args)] = first
                digest = lambda value: hashlib.sha256(value.encode("utf8")).hexdigest()
                cases.append(dict(fixture=name, command=["python", "sael.py", "--project", "<fixture>", *args],
                                  hashSeeds=["0", "12345"], exitCodes=[first[0], second[0]],
                                  diagnosticLines=first[1].splitlines(),
                                  stdoutSha256=[digest(first[1]), digest(second[1])],
                                  stderrSha256=[digest(first[2]), digest(second[2])],
                                  stdout=first[1], stderr=first[2]))
            self.assertEqual(sources(project), before)                                  # no source file was touched
            cases.append(dict(fixture=name, sourcesUnchanged=True, sourceSha256=before))
        self.assertNotEqual(outputs["drifted", ("check",)][1], outputs["clean", ("check",)][1],
                            "the drifted fixture should report something different")
        diff = [line for line in outputs["drifted", ("check",)][1].splitlines() if line not in outputs["clean", ("check",)][1].splitlines()]
        cases.append(dict(comparison="drifted-vs-clean check", linesOnlyInDrifted=diff))
        self.assertFalse(self.log.exists() and self.log.read_text(encoding="utf-8").strip(),
                         "network access was attempted: " + (self.log.read_text(encoding="utf-8") if self.log.exists() else ""))
        if destination := os.environ.get("SAEL_OFFLINE_REPORT"):
            report = build_report(cases, os.environ)
            path = Path(destination)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8")

    def test_report_names_the_github_commit_when_given(self):
        report = build_report([], {"GITHUB_SHA": "abc123"})
        self.assertEqual((report["commit"], report["commitSource"]), ("abc123", "GITHUB_SHA"))

    def test_report_falls_back_to_the_local_head_commit(self):
        report = build_report([], {"GITHUB_SHA": ""})
        self.assertEqual((report["commit"], report["commitSource"]), (head_commit(), "git HEAD"))
        self.assertRegex(report["commit"], r"^[0-9a-f]{40}$")

    def test_report_has_no_commit_outside_git(self):
        with unittest.mock.patch.object(subprocess, "run", side_effect=OSError("no git")):
            self.assertIsNone(head_commit())

    def test_the_blocker_really_blocks(self):
        probe = subprocess.run([sys.executable, "-c", "import socket\ntry:\n socket.create_connection(('127.0.0.1', 9), 1)\nexcept OSError as e:\n print('blocked', e)"],
                               capture_output=True, text=True, env=self.env, timeout=30)
        self.assertIn("blocked", probe.stdout)
        self.assertTrue(self.log.read_text(encoding="utf-8").strip())                    # and the attempt was recorded


if __name__ == "__main__":
    unittest.main()
