"""DEV-011/018, SP-AT-04. No writes outside an isolated root."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import sael


class InitTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "IP"

    def init(self, *args):
        params = sael.parse(["init", "--root", str(self.root), *args])
        reply, status = sael.execute(params)
        self.assertEqual(status, 0)
        return reply

    def test_existing_fifo_cli_dry_run_init_and_index_preserve_sources(self):
        fixture = ROOT / "examples" / "sync_fifo"
        self.root.mkdir()
        for name in ("specs", "rtl", "verif"):
            shutil.copytree(fixture / name, self.root / name)

        def source_hashes():
            return {p.relative_to(self.root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for name in ("specs", "rtl", "verif") for p in (self.root / name).rglob("*") if p.is_file()}

        env = dict(os.environ, LOCALAPPDATA=str(self.root.parent / "cache"), PYTHONUTF8="1")
        def cli(*args):
            result = subprocess.run([sys.executable, "-B", str(ROOT / "sael.py"), "--project", str(self.root),
                                     "--format", "json", *args], capture_output=True, text=True,
                                    encoding="utf8", env=env, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
            return json.loads(result.stdout)

        before = source_hashes()
        args = ("init", "--spec", "specs/fifo.md", "--rtl", "rtl/sync_fifo.sv", "--top", "sync_fifo",
                "--link", "REQ-FIFO-002:27")
        preview = cli(*args, "--dry-run")
        self.assertFalse((self.root / ".sael").exists())
        self.assertFalse((self.root / "sael.project.yaml").exists())
        self.assertEqual(source_hashes(), before)
        created = cli(*args)
        self.assertEqual(preview["planned"], created["planned"])
        indexed = cli("index", "--full")
        self.assertGreater(indexed["records"], 0)
        self.assertEqual(indexed["links"], 1)
        self.assertEqual(source_hashes(), before)
        if destination := os.environ.get('SAEL_INIT_EVIDENCE'):
            import platform
            head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True,
                                  text=True, check=True).stdout.strip()
            evidence = dict(issue=67, commit=head, platform=platform.platform(), python=platform.python_version(),
                reproduce='python -m unittest discover -s tests/unit -p test_init.py -k existing_fifo_cli_dry_run_init_and_index_preserve_sources',
                fixture='sync_fifo specs, rtl, verif copied without sidecars', sourceSha256Before=before,
                sourceSha256After=source_hashes(), dryRunCreatedSidecars=False, indexRecords=indexed['records'],
                indexLinks=indexed['links'], result='pass', independentReview='pending')
            Path(destination).write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + '\n', encoding='utf8')

    def test_example_rtl_and_spec_originals_match_pinned_digests(self):
        pinned = {
            "rtl/sync_fifo.sv": "248e05ad2670443fb0e48d30da38a4015cffd325c79c97aa4eb74bef6a87d7ad",
            "specs/fifo.md": "f53d590f75012802457b7f39b39bd2b7be471eaca8f5916be862daffd47c656c",
            "specs/fifo-diagram.svg": "d2974d50d8c6aec048f716ab625ee82092dced189d460429aaecc09043275600",
            "verif/fifo_sva.sv": "2ded8e62112d59c4a7f66351b93dc3624d4b2c7d96f70bb4b8b5f0ac2e56ddd2",
            "verif/fifo_verilator.cpp": "ccca9296699676f0f0c7f70d6971b847a6b6a37df72e8088c2c54e187f8752e0",
        }
        fixture = ROOT / "examples" / "sync_fifo"
        actual = {rel: hashlib.sha256((fixture / rel).read_bytes()).hexdigest() for rel in pinned}
        self.assertEqual(actual, pinned)

    def test_demo(self):
        dry = self.init("--dry-run")
        self.assertFalse(self.root.exists())
        self.assertEqual(dry["planned"], self.init()["planned"])
        model = model_loader.load(self.root)
        self.assertEqual(len(model.valid_traces), 1)
        self.assertEqual(len(model.resolved), 2)
        self.assertFalse(model.reviews)
        self.assertTrue(any(e["message"] == "Missing verified_by" for e in model.diagnostics))
        with self.assertRaises(ValueError):
            self.init()

    def test_import(self):
        self.root.mkdir()
        spec, rtl = self.root / "仕様.md", self.root / "logic.sv"
        spec.write_bytes("## REQ-RDY-1 Ready\r\n  入力が有効なら\r\n出力する。\r\n".encode())
        rtl.write_bytes(b"module logic_top;\r\n  assign ready = valid;\r\nendmodule\r\n")
        originals = {p: p.read_bytes() for p in self.root.iterdir()}
        args = ["--spec", spec.name, "--rtl", rtl.name, "--top", "logic_top", "--link", "REQ-RDY-1:2"]
        self.init(*args, "--dry-run")
        self.assertEqual(originals, {p: p.read_bytes() for p in self.root.iterdir()})
        self.init(*args)
        self.assertTrue(all(p.read_bytes() == data for p, data in originals.items()))
        model = model_loader.load(self.root)
        self.assertEqual(model.records["REQ-RDY-1"]["statement"], "入力が有効なら\n出力する。")
        self.assertEqual(model.profiles["default"]["topModules"], ["logic_top"])
        self.assertEqual(sael.at_source(model, "logic.sv", 2, 4)["entityIds"], ["REQ-RDY-1"])

    def test_errors(self):
        self.root.mkdir()
        spec = self.root / "input.md"
        spec.write_text("## REQ-ID\none\n## REQ-ID\ntwo", "utf8")
        (self.root / "m.sv").write_text("module m;\nendmodule\n", "utf8")
        args = ["--spec", "input.md", "--rtl", "m.sv"]
        for bad in [[], ["--link", "REQ-ID:5"], ["--spec", "../input.md"],
                    ["--spec", str(spec)], ["--requirement", "REQ-S:20"]]:
            with self.assertRaises(ValueError):
                self.init(*args, *bad)
        self.assertFalse((self.root / ".sael").exists())
        self.init(*args, "--requirement", "REQ-USER:2", "--link", "REQ-USER:1", "--link", "REQ-USER:2")
        model = model_loader.load(self.root)
        self.assertEqual(len(model.resolved), 3)
        self.assertEqual(len(model.valid_traces), 1)

    def test_collision(self):
        import os
        link = os.link

        def collision(src, dst):
            if dst.name == "sael.project.yaml":
                dst.write_bytes(b"other writer")
            link(src, dst)

        with patch("project_init.os.link", side_effect=collision), self.assertRaises(FileExistsError):
            self.init()
        self.assertEqual((self.root / "sael.project.yaml").read_bytes(), b"other writer")
        self.assertFalse((self.root / "rtl/sael_gate.sv").exists())


if __name__ == "__main__":
    unittest.main()
