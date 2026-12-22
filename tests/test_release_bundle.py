import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_bundle


class ReleaseBundleTest(unittest.TestCase):
    def test_source_files_exclude_untracked_project_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            for name in ("README.md", "requirements.txt", "viewer/app/app.js",
                         "examples/sync_fifo/.sael/private-review.json"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("sample", encoding="utf8")
            subprocess.run(["git", "add", "README.md", "requirements.txt", "viewer/app/app.js"],
                           cwd=root, check=True)
            with patch.object(release_bundle, "ROOT", root), patch.object(
                    release_bundle, "runtime_sources", return_value=[]):
                names = {p.relative_to(root).as_posix() for p in release_bundle.source_files()}
            self.assertEqual(names, {"README.md", "requirements.txt", "viewer/app/app.js"})

    def test_rebuild_uses_verified_distribution_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item = root / "README.md"
            item.write_text("original", encoding="utf8")
            (root / release_bundle.MANIFEST).write_text(
                json.dumps({"README.md": release_bundle.digest(item)}), encoding="utf8")
            with patch.object(release_bundle, "ROOT", root):
                self.assertEqual(release_bundle.bundled_paths(), {Path("README.md")})
                item.write_text("modified", encoding="utf8")
                with self.assertRaises(ValueError):
                    release_bundle.bundled_paths()

    def test_runtime_imports_from_isolated_bundle(self):
        sources = release_bundle.runtime_sources()
        names = {path.name for path in sources}
        self.assertTrue({"serve.py", "matrix_index.py", "task_router.py", "static_assets.py"} <= names)
        with tempfile.TemporaryDirectory() as tmp:
            for path in sources:
                shutil.copyfile(path, Path(tmp) / path.name)
            result = subprocess.run(
                [sys.executable, "-I", "-c",
                 "import sys; sys.path.insert(0, sys.argv[1]); import serve, sael", tmp],
                capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_offline_fixture_inspection_from_staged_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in release_bundle.runtime_sources():
                shutil.copyfile(path, root / path.name)
            for folder in ("schemas", "api", "db", "viewer", "examples/sync_fifo"):
                shutil.copytree(release_bundle.ROOT / folder, root / folder)
            result = subprocess.run(
                [sys.executable, "-I", "-c",
                 "import sys, runpy; sys.path.insert(0, sys.argv.pop(1)); "
                 "runpy.run_module('sael', run_name='__main__')",
                 tmp, "--project", str(root / "examples/sync_fifo"), "--format", "json",
                 "inspect", "REQ-FIFO-002", "--depth", "1"],
                cwd=tmp, capture_output=True, text=True, encoding="utf8", check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["data"]["record"]["id"], "REQ-FIFO-002")

    def test_offline_elaboration_from_staged_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in release_bundle.runtime_sources():
                shutil.copyfile(path, root / path.name)
            for folder in ("schemas", "api", "db", "viewer", "examples/sync_fifo"):
                shutil.copytree(release_bundle.ROOT / folder, root / folder)
            script = (
                "import sys,time; from pathlib import Path; from threading import BoundedSemaphore; "
                "sys.path.insert(0,sys.argv[1]); import model_loader; from elaboration_jobs import ElaborationJobs; "
                "m=model_loader.load(Path(sys.argv[1])/'examples/sync_fifo'); "
                "assert not m.fatal, m.fatal; jobs=ElaborationJobs(BoundedSemaphore(1)); job=jobs.start(m); "
                "deadline=time.monotonic()+30\n"
                "while job['state'] in ('queued','running') and time.monotonic()<deadline:\n"
                " time.sleep(.05); job=jobs.get(job['jobId'],m.snapshot_id)\n"
                "assert job['state']=='completed', job\n"
                "assert m.elaboration_result['status']=='elaborated', m.elaboration_result\n"
                "assert m.elaboration_result['items'], m.elaboration_result\n")
            result = subprocess.run([sys.executable, '-I', '-B', '-c', script, tmp], cwd=tmp,
                                    capture_output=True, text=True, encoding='utf8', timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_fixture_starts_from_new_and_rebuilt_bundles(self):
        real_run = subprocess.run

        def run_without_pip(command, *args, **kwargs):
            if "pip" in command:
                return subprocess.CompletedProcess(command, 0, "", "")
            return real_run(command, *args, **kwargs)

        def start_and_query(bundle):
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            proc = subprocess.Popen(
                [sys.executable, "-E", "-s", "-B", str(bundle / "sael.py"), "--project",
                 str(bundle / "examples/sync_fifo"), "serve", "--no-open", "--port", str(port)],
                cwd=bundle, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf8")
            try:
                line = proc.stdout.readline()
                self.assertTrue(line.startswith("http://127.0.0.1:"), line + (proc.stderr.read() if proc.poll() else ""))
                url = line.split()[0]
                with urllib.request.urlopen(url + "api/status", timeout=30) as response:
                    self.assertEqual(response.status, 200)
                    status = json.loads(response.read())
                with urllib.request.urlopen(url, timeout=30) as response:
                    self.assertEqual(response.status, 200)
                return status
            finally:
                proc.terminate()
                try:
                    proc.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()

        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            wheelhouse = tmp / "wheels"
            wheelhouse.mkdir()
            with ZipFile(wheelhouse / "demo-1.0-py3-none-any.whl", "w") as wheel:
                wheel.writestr("demo-1.0.dist-info/METADATA", "Name: demo\nVersion: 1.0\n")
            with patch.object(release_bundle.subprocess, "run", run_without_pip):
                release_bundle.build(wheelhouse, tmp / "new")
            release_bundle.verify(tmp / "new")
            first = start_and_query(tmp / "new")

            existing = tmp / "existing"
            with patch.object(release_bundle, "ROOT", tmp / "new"), patch.object(
                    release_bundle.subprocess, "run", run_without_pip):
                release_bundle.build(tmp / "new" / "wheels", existing)
            release_bundle.verify(existing)
            self.assertEqual(json.loads((existing / "manifest.json").read_text(encoding="utf8")).keys(),
                             json.loads((tmp / "new" / "manifest.json").read_text(encoding="utf8")).keys())
            self.assertEqual(start_and_query(existing).get("state"), first.get("state"))

            (existing / "serve.py").write_text("# tampered\n", encoding="utf8")
            bad = subprocess.run([sys.executable, "-E", "-s", "-B", str(existing / "release_bundle.py"),
                                  "verify", str(existing)], capture_output=True, text=True, encoding="utf8")
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("serve.py", bad.stderr)

    def test_wheel_metadata_and_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "demo-1.0-py3-none-any.whl"
            with ZipFile(path, "w") as wheel:
                wheel.writestr("demo-1.0.dist-info/METADATA",
                               "Name: demo\nVersion: 1.0\nLicense-Expression: MIT\n")
            info = release_bundle.wheel_info(path)
            self.assertEqual((info["name"], info["version"], info["license"]), ("demo", "1.0", "MIT"))
            self.assertEqual(info["sha256"], release_bundle.digest(path))

    def test_manifest_detects_changes_missing_and_extra_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.py"
            source.write_text("original", encoding="utf8")
            (root / "manifest.json").write_text(json.dumps({"source.py": release_bundle.digest(source)}),
                                                encoding="utf8")
            release_bundle.verify(root)
            source.write_text("changed", encoding="utf8")
            with self.assertRaises(ValueError):
                release_bundle.verify(root)
            source.unlink()
            with self.assertRaises(ValueError):
                release_bundle.verify(root)
            source.write_text("original", encoding="utf8")
            (root / "extra").write_text("extra", encoding="utf8")
            with self.assertRaises(ValueError):
                release_bundle.verify(root)

    def test_rejects_output_inside_source_tree(self):
        with self.assertRaises(ValueError):
            release_bundle.build(Path("unused"), release_bundle.ROOT / "docs" / "bundle")
