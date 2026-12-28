"""Focused provenance tests for the L2 Workbench adapter; no simulator required."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import run_l2_mshr_workbench as adapter


class L2WorkbenchAdapterTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        shutil.copytree(ROOT / "examples/l2_mshr", self.project)
        # Match the fixture's registered LF hashes in the disposable copy only.
        for folder in ("specs", "rtl", "verif"):
            for path in (self.project / folder).rglob("*"):
                if path.is_file():
                    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))

    def bundle(self):
        hashes, tb = adapter.source_state(self.project)
        checks = adapter.directed.EXPECTED
        return dict(sourceHashes=hashes, testbenchHash=tb, checks=checks,
                    output="\n".join("CHECK " + " ".join(row) for row in checks),
                    startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:00:01Z",
                    toolVersion="mocked Verilator")

    def test_live_runner_result_is_bound_to_current_inputs(self):
        bundle = self.bundle()
        with patch.object(adapter.subprocess, "run", return_value=SimpleNamespace(stdout=json.dumps(bundle))) as run:
            result = adapter.run(self.project)
        self.assertTrue(result["written"])
        self.assertEqual(run.call_args.args[0][1], "-B")
        model = adapter.model_loader.load(self.project)
        self.assertEqual(model.runs[result["id"]], "current")
        self.assertEqual(model.execution["REQ-MSHR-003"], "pass")
        self.assertEqual(model.execution["REQ-MSHR-002"], "pass")
        self.assertEqual(model.execution["REQ-MSHR-005"], "pass")
        record = model.records[result["id"]]
        self.assertEqual(record["provenance"], "real")
        self.assertEqual(len(record["results"]), 5)
        self.assertIn(record["commandArtifactId"], record["artifacts"])

    def test_changed_project_source_is_rejected_before_running(self):
        source = self.project / "rtl/l2_mshr_table.sv"
        source.write_bytes(source.read_bytes() + b"\n// changed\n")
        with patch.object(adapter.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                adapter.run(self.project)
            run.assert_not_called()

    def test_incomplete_or_wrong_source_bundle_is_rejected(self):
        bundle = self.bundle()
        state = adapter.source_state(self.project)
        merge_only = dict(bundle, checks=bundle["checks"][:3], output="\n".join(bundle["output"].splitlines()[:3]))
        for bad in (dict(bundle, checks=[]), dict(bundle, output="CHECK VP-MSHR-02 CP-01 PASS"),
                    dict(bundle, testbenchHash="0" * 64), merge_only):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                adapter.validate_bundle(bad, state)

    def test_changed_runner_output_does_not_publish(self):
        bundle = dict(self.bundle(), checks=[])
        with patch.object(adapter.subprocess, "run", return_value=SimpleNamespace(stdout=json.dumps(bundle))):
            with self.assertRaises(ValueError):
                adapter.run(self.project)
        self.assertFalse((self.project / ".sael/evidence").exists())


if __name__ == "__main__":
    unittest.main()
