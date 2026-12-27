"""AT-011/AT-025: the CLI check and the verification matrix agree on the same unlinked input.

Each case copies the FIFO fixture to a temporary directory. ``sael.py check`` runs twice as a
separate process with connections to anything but the loopback address refused, so the
result cannot depend on an LLM or the network. The matrix is read from what ``sael.py serve``
publishes: the browser's matrix (viewer/features/trace-graph/matrix-data.js, used for small snapshots) and the
server's MatrixIndex (used for large ones) are both evaluated on that snapshot.
"""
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
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from matrix_index import MatrixIndex

# Run sael.py as __main__ with every non-loopback connection refused.
OFFLINE = """
import ipaddress, os, runpy, socket, sys
def allowed(address):
    if not isinstance(address, tuple):
        return True
    try:
        return ipaddress.ip_address(address[0]).is_loopback
    except ValueError:
        return address[0] == "localhost"
def guard(original):
    def connect(self, address, *rest):
        if not allowed(address):
            raise OSError("network disabled for the offline check")
        return original(self, address, *rest)
    return connect
socket.socket.connect = guard(socket.socket.connect)
socket.socket.connect_ex = guard(socket.socket.connect_ex)
sys.argv = [sys.argv[1], *sys.argv[2:]]
sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[0])))
runpy.run_path(sys.argv[0], run_name="__main__")
"""

MATRIX_JS = """
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
const [module, snapshot] = process.argv.slice(2)
const {matrixQuery} = await import(pathToFileURL(module).href)
const data = JSON.parse(readFileSync(snapshot, 'utf8'))
const page = matrixQuery(data.records, data.profileId)({term: '', flag: '', start: 0, size: 100, ticket: 1})
console.log(JSON.stringify({total: page.total, summary: page.summary,
  items: page.items.map(row => ({req: row.req.id, ob: row.ob && row.ob.id, flags: [...row.flags]}))}))
"""

FLAG_FOR = {"implemented_by": "RTL 不足", "verified_by": "パターン未リンク"}
CANDIDATE_FLAG = "パターン候補のみ"
CASES = {
    "control": [],
    "rtl_link_removed": ["TR-RTL-003-A.json"],
    "pattern_link_removed": ["TR-VP-006-01-006.json"],
}
EXPECTED = {
    "control": set(),
    "rtl_link_removed": {("REQ-FIFO-003-A", "implemented_by")},
    "pattern_link_removed": {("REQ-FIFO-006", "verified_by")},
}


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class OfflineDiagnosticsMatrixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.env = {key: value for key, value in os.environ.items()
                   if key.lower() not in {"http_proxy", "https_proxy", "all_proxy"}}
        cls.env["LOCALAPPDATA"] = str(Path(cls.temp.name) / "cache")
        cls.env["PYTHONDONTWRITEBYTECODE"] = "1"
        cls.env["PYTHONUTF8"] = "1"  # child output is decoded as UTF-8 on Windows too
        cls.projects = {}
        for name, removed in CASES.items():
            project = shutil.copytree(ROOT / "examples/sync_fifo", Path(cls.temp.name) / name)
            for file_name in removed:
                (project / ".sael/traces" / file_name).unlink()
            cls.projects[name] = project

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def check(self, project, *options):
        return subprocess.run(
            [sys.executable, "-c", OFFLINE, str(ROOT / "sael.py"), "--project", str(project),
             "--format", "json", "check", *options],
            cwd=self.temp.name, env=self.env, capture_output=True, timeout=300)

    def snapshot(self, project):
        port = free_port()
        server = subprocess.Popen(
            [sys.executable, "-c", OFFLINE, str(ROOT / "sael.py"), "--project", str(project),
             "serve", "--port", str(port), "--no-open"],
            cwd=self.temp.name, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
        try:
            line = server.stdout.readline()
            if not line.startswith(f"http://127.0.0.1:{port}/"):
                server.kill()
                self.fail(line + server.stderr.read())
            deadline = time.monotonic() + 120
            while True:
                # The first responses report the background index job until it is published.
                with urlopen(f"http://127.0.0.1:{port}/api/snapshot", timeout=60) as response:
                    data = json.loads(response.read())
                if "snapshotId" in data:
                    return data
                self.assertEqual("running", data.get("state"), data)
                self.assertLess(time.monotonic(), deadline, "snapshot was not published")
                time.sleep(0.2)
        finally:
            server.terminate()
            server.wait(timeout=30)
            server.stdout.close()
            server.stderr.close()

    def missing_links(self, diagnostics):
        missing = set()
        for item in diagnostics:
            if item["ruleId"] == "TRC-001" and item["message"].startswith("Missing "):
                self.assertTrue(item["blocking"], item)
                missing.add((item["entityId"], item["message"].removeprefix("Missing ")))
        return missing

    def flagged(self, rows):
        return {(row["req"], relation) for row in rows
                for relation, flag in FLAG_FOR.items() if flag in row["flags"] or
                (relation == "verified_by" and CANDIDATE_FLAG in row["flags"])}

    def candidate_flagged(self, rows):
        return {(row["req"], "verified_by") for row in rows if CANDIDATE_FLAG in row["flags"]}

    def candidate_links(self, diagnostics):
        # The matrix requires approval. The CLI reports candidate-only links
        # separately from absent links, which are blocking in normal mode.
        return {(item["entityId"], item["message"].removeprefix("Only candidates for "))
                for item in diagnostics if item["ruleId"] == "TRC-001"
                and item["message"].startswith("Only candidates for ")}

    def test_cli_check_and_matrix_report_the_same_unlinked_requirements(self):
        node = shutil.which("node")
        for name, project in self.projects.items():
            with self.subTest(case=name):
                first, second = self.check(project), self.check(project)
                self.assertEqual(b"", first.stderr + second.stderr)
                self.assertEqual(first.returncode, second.returncode)
                self.assertEqual(first.stdout, second.stdout)
                result = json.loads(first.stdout)
                self.assertEqual(json.loads(second.stdout)["diagnostics"], result["diagnostics"])
                missing = self.missing_links(result["diagnostics"])
                self.assertEqual(EXPECTED[name], missing)
                self.assertEqual(1 if missing else 0, first.returncode)
                self.assertEqual(len(missing), result["summary"]["blocking"])
                matrix_gaps = missing | self.candidate_links(result["diagnostics"])

                snapshot = self.snapshot(project)
                self.assertEqual(result["snapshotId"], snapshot["snapshotId"])
                server_page = MatrixIndex(snapshot["records"], snapshot["profileId"]).page(size=100)
                server_rows = [{"req": row["req"]["id"], "ob": row["ob"] and row["ob"]["id"],
                                "flags": row["flags"]} for row in server_page["items"]]
                self.assertEqual(server_page["total"], len(server_rows))
                self.assertEqual(matrix_gaps, self.flagged(server_rows))
                self.assertEqual({link for link in self.candidate_links(result["diagnostics"]) if link[1] == "verified_by"},
                                 self.candidate_flagged(server_rows))
                if node:
                    script = Path(self.temp.name) / "matrix.mjs"
                    script.write_text(MATRIX_JS, "utf8")
                    data = Path(self.temp.name) / f"{name}-snapshot.json"
                    data.write_text(json.dumps(snapshot), "utf8")
                    browser = json.loads(subprocess.run(
                        [node, str(script), str(ROOT / "viewer/features/trace-graph/matrix-data.js"), str(data)],
                        check=True, capture_output=True, encoding="utf-8", timeout=60).stdout)
                    self.assertEqual(matrix_gaps, self.flagged(browser["items"]))
                    self.assertEqual(server_rows, browser["items"])
                    self.assertEqual(server_page["summary"], browser["summary"])

    def test_strict_check_fails_with_trc001_for_unlinked_requirements(self):
        for name, project in self.projects.items():
            with self.subTest(case=name):
                strict = self.check(project, "--strict")
                self.assertEqual(b"", strict.stderr)
                result = json.loads(strict.stdout)
                missing = self.missing_links(result["diagnostics"])
                self.assertEqual(EXPECTED[name], missing)
                self.assertEqual(1 if missing or not result["complete"] else 0, strict.returncode)

    def test_offline_guard_refuses_outside_connections(self):
        script = Path(self.temp.name) / "probe.py"
        script.write_text("import socket\n"
                          "try:\n    socket.create_connection(('192.0.2.1', 9), timeout=1)\n"
                          "except OSError as error:\n    print(error)\n", "utf8")
        result = subprocess.run([sys.executable, "-c", OFFLINE, str(script)], cwd=self.temp.name,
                                env=self.env, capture_output=True, encoding="utf-8", timeout=30)
        self.assertIn("network disabled for the offline check", result.stdout)


if __name__ == "__main__":
    unittest.main()
