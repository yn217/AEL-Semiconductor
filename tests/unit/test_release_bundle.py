import json
import os
import re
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

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import release_bundle


class ReleaseBundleTest(unittest.TestCase):
    def test_wheel_includes_runtime_candidate_schemas(self):
        # Installed wheels copy resources listed in MANIFEST.in. Both schemas
        # are read at runtime, including when opening a project with candidates.
        manifest = set((release_bundle.ROOT / 'MANIFEST.in').read_text(encoding='utf8').splitlines())
        for name in ('ai-spec-authoring-candidate', 'chiplet-instance-candidate'):
            path = f'contracts/schemas/{name}.schema.json'
            self.assertTrue((release_bundle.ROOT / path).is_file())
            self.assertTrue('include ' + path in manifest, path)

    def test_wheel_lists_runtime_flat_modules(self):
        config = (release_bundle.ROOT / 'pyproject.toml').read_text(encoding='utf8')
        module_list = config.split('py-modules = [', 1)[1].split(']', 1)[0]
        declared = set(re.findall(r'"([^"]+)"', module_list))
        runtime = {p.stem for p in release_bundle.runtime_sources() if p.parent == release_bundle.ROOT}
        # The two compatibility launchers are replaced by package entry points.
        self.assertEqual(runtime - declared - {'sael', 'serve'}, set())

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
                staged = Path(tmp) / path.relative_to(release_bundle.ROOT)
                staged.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, staged)
            for folder in ("contracts", "viewer"):
                shutil.copytree(release_bundle.ROOT / folder, Path(tmp) / folder)
            result = subprocess.run(
                [sys.executable, "-I", "-c",
                 "import sys; sys.path.insert(0, sys.argv[1]); import serve, sael", tmp],
                capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_offline_fixture_inspection_from_staged_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in release_bundle.runtime_sources():
                staged = root / path.relative_to(release_bundle.ROOT)
                staged.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, staged)
            for folder in ("contracts", "viewer", "examples/sync_fifo"):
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
                staged = root / path.relative_to(release_bundle.ROOT)
                staged.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, staged)
            for folder in ("contracts", "viewer", "examples/sync_fifo"):
                shutil.copytree(release_bundle.ROOT / folder, root / folder)
            script = (
                "import sys,time; from pathlib import Path; from threading import BoundedSemaphore; "
                "sys.path.insert(0,sys.argv[1]); sys.path.insert(0,str(Path(sys.argv[1])/'src')); "
                "import model_loader; from sael.ai.elaboration_jobs import ElaborationJobs; "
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

    @staticmethod
    def _real_pip_dry_run_skipped():
        real_run = subprocess.run

        def run(command, *args, **kwargs):
            if "--dry-run" in command:
                return subprocess.CompletedProcess(command, 0, "", "")
            return real_run(command, *args, **kwargs)
        return patch.object(release_bundle.subprocess, "run", run)

    @staticmethod
    def _install_command(bundle):
        if sys.platform == "win32":
            return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(bundle / "install.ps1")]
        return ["sh", str(bundle / "install.sh")]

    @staticmethod
    def _venv_python(tmp):
        return tmp / ".venv-sael" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")

    def _tiny_wheelhouse(self, tmp):
        wheelhouse = tmp / "wheels"
        wheelhouse.mkdir()
        with ZipFile(wheelhouse / "demo_pkg-1.0-py3-none-any.whl", "w") as wheel:
            wheel.writestr("demo_pkg/__init__.py", "VALUE = 42\n")
            wheel.writestr("demo_pkg-1.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: demo-pkg\nVersion: 1.0\n")
            wheel.writestr("demo_pkg-1.0.dist-info/WHEEL",
                           "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            wheel.writestr("demo_pkg-1.0.dist-info/RECORD", "")
        return wheelhouse

    def test_generated_install_script_installs_into_isolated_venv(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            with self._real_pip_dry_run_skipped():
                release_bundle.build(self._tiny_wheelhouse(tmp), tmp / "bundle")
            result = subprocess.run(self._install_command(tmp / "bundle"), capture_output=True,
                                    text=True, encoding="utf8", errors="replace", timeout=300)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            probe = subprocess.run([str(self._venv_python(tmp)), "-c",
                                    "import sys, demo_pkg; print(demo_pkg.VALUE, sys.prefix != sys.base_prefix)"],
                                   capture_output=True, text=True, encoding="utf8")
            self.assertEqual(probe.stdout.split(), ["42", "True"], probe.stderr)
            again = subprocess.run(self._install_command(tmp / "bundle"), capture_output=True, text=True,
                                   encoding="utf8", errors="replace", timeout=300)
            self.assertNotEqual(again.returncode, 0)

    def test_install_script_rejects_tampered_bundle_and_creates_no_venv(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            with self._real_pip_dry_run_skipped():
                release_bundle.build(self._tiny_wheelhouse(tmp), tmp / "bundle")
            (tmp / "bundle" / "serve.py").write_text("# tampered\n", encoding="utf8")
            result = subprocess.run(self._install_command(tmp / "bundle"), capture_output=True,
                                    text=True, encoding="utf8", errors="replace", timeout=300)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((tmp / ".venv-sael").exists())

    def test_install_script_rejects_wheel_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            with self._real_pip_dry_run_skipped():
                release_bundle.build(self._tiny_wheelhouse(tmp), tmp / "bundle")
            lock = tmp / "bundle" / "requirements.lock"
            lock.write_text(lock.read_text(encoding="utf8").replace("--hash=sha256:", "--hash=sha256:0"),
                            encoding="utf8")
            manifest = tmp / "bundle" / "manifest.json"
            files = json.loads(manifest.read_text(encoding="utf8"))
            files["requirements.lock"] = release_bundle.digest(lock)
            manifest.write_text(json.dumps(files), encoding="utf8")
            result = subprocess.run(self._install_command(tmp / "bundle"), capture_output=True,
                                    text=True, encoding="utf8", errors="replace", timeout=300)
            self.assertNotEqual(result.returncode, 0)
            probe = subprocess.run([str(self._venv_python(tmp)), "-c", "import demo_pkg"],
                                   capture_output=True, text=True, errors="replace")
            self.assertNotEqual(probe.returncode, 0)

    @unittest.skipUnless(os.environ.get("SAEL_TEST_WHEELHOUSE"),
                         "set SAEL_TEST_WHEELHOUSE to a wheelhouse for requirements.txt")
    def test_fixture_starts_in_venv_created_by_install_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            release_bundle.build(Path(os.environ["SAEL_TEST_WHEELHOUSE"]), tmp / "bundle")
            release_bundle.verify(tmp / "bundle")
            rebuilt_parent = tmp / "rebuilt"
            rebuilt_parent.mkdir()
            with patch.object(release_bundle, "ROOT", tmp / "bundle"):
                release_bundle.build(tmp / "bundle" / "wheels", rebuilt_parent / "bundle")
            release_bundle.verify(rebuilt_parent / "bundle")
            self.assertEqual(json.loads((tmp / "bundle/manifest.json").read_text(encoding="utf8")).keys(),
                             json.loads((rebuilt_parent / "bundle/manifest.json").read_text(encoding="utf8")).keys())
            first = self._check_installed_fixture(tmp)
            second = self._check_installed_fixture(rebuilt_parent)
            self.assertEqual(first, second)
            self.assertEqual((tmp / "bundle/requirements.lock").read_bytes(),
                             (rebuilt_parent / "bundle/requirements.lock").read_bytes())

    def _check_installed_fixture(self, tmp):
        result = subprocess.run(self._install_command(tmp / "bundle"), capture_output=True,
                                text=True, encoding="utf8", errors="replace", timeout=600)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        proc = subprocess.Popen(
            [str(self._venv_python(tmp)), "-B", str(tmp / "bundle" / "sael.py"), "--project",
             str(tmp / "bundle" / "examples/sync_fifo"), "serve", "--no-open", "--port", str(port)],
            cwd=tmp / "bundle", stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf8")
        try:
            line = proc.stdout.readline()
            self.assertTrue(line.startswith("http://127.0.0.1:"), line + (proc.stderr.read() if proc.poll() else ""))
            import time
            deadline = time.monotonic() + 30
            while True:
                with urllib.request.urlopen(line.split()[0] + "api/status", timeout=30) as response:
                    status = json.load(response)
                if status.get("snapshotId"):
                    break
                self.assertLess(time.monotonic(), deadline, status)
                time.sleep(0.1)
            packages = subprocess.run([str(self._venv_python(tmp)), "-m", "pip", "list", "--format=json"],
                                      capture_output=True, text=True, check=True, timeout=60)
            fixture = tmp / "bundle/examples/sync_fifo"
            sources = {p.relative_to(fixture).as_posix(): release_bundle.digest(p)
                       for folder in ("specs", "rtl") for p in (fixture / folder).rglob("*") if p.is_file()}
            return (status["snapshotId"], sorted(json.loads(packages.stdout), key=lambda p: p["name"]), sources)
        finally:
            proc.terminate()
            try:
                proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()

    def test_source_diff_lists_added_removed_and_modified_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, stage = Path(tmp) / "src", Path(tmp) / "stage"
            for base, files in ((root, {"same.py": "a", "changed.py": "old", "dropped.py": "x"}),
                                (stage, {"same.py": "a", "changed.py": "new", "wheels/w.whl": "w",
                                         "manifest.json": "ignored"})):
                for name, text in files.items():
                    (base / name).parent.mkdir(parents=True, exist_ok=True)
                    (base / name).write_text(text, encoding="utf8")
            names = {Path(n) for n in ("same.py", "changed.py", "dropped.py")}
            with patch.object(release_bundle, "ROOT", root), patch.object(
                    release_bundle, "bundled_paths", return_value=names):
                self.assertEqual(release_bundle.source_diff(stage), dict(
                    added=["wheels/w.whl"], removed=["dropped.py"], modified=["changed.py"]))

    def test_build_writes_source_diff_artifact_covered_by_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            with self._real_pip_dry_run_skipped():
                release_bundle.build(self._tiny_wheelhouse(tmp), tmp / "bundle")
            diff = json.loads((tmp / "bundle" / release_bundle.DIFF).read_text(encoding="utf8"))
            self.assertEqual(diff["modified"], [])
            for name in ("requirements.lock", "sbom.json", "install.ps1", "install.sh", "wheels/demo_pkg-1.0-py3-none-any.whl"):
                self.assertIn(name, diff["added"])
            self.assertIn("tests/unit/test_release_bundle.py", diff["removed"])
            self.assertIn(release_bundle.DIFF, json.loads((tmp / "bundle" / "manifest.json").read_text(encoding="utf8")))
            (tmp / "bundle" / release_bundle.DIFF).write_text("{}", encoding="utf8")
            with self.assertRaises(ValueError):
                release_bundle.verify(tmp / "bundle")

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
