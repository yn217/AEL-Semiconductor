import hashlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from sael.integration import eda_adapter as adapter
from sael.integration.eda_import_journal import ImportJournal
from sael.integration.eda_workbench_view import workbench_page
from unit.test_eda_adapter import CTX, IMPORT_CAP, make


class ImportJournalTest(unittest.TestCase):
    def test_history_survives_reopen_and_conflicts_do_not_replace(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "imports.sqlite3"
            journal = ImportJournal(path)
            manifest, files = make("delay,1500,ps,top.u,REQ-1\n")
            preview = journal.import_report(manifest, files, IMPORT_CAP, CTX, dry_run=True)
            self.assertTrue(preview["complete"])
            self.assertEqual(journal.history(CTX)["items"], [])
            result = journal.import_report(manifest, files, IMPORT_CAP, CTX)
            self.assertEqual(result["records"][0]["normalizedUnit"], "s")
            self.assertEqual(result["records"][0]["originalUnit"], "ps")
            journal = ImportJournal(path)
            self.assertTrue(journal.import_report(manifest, files, IMPORT_CAP, CTX)["replayed"])
            other, other_files = make("delay,2,ns,top.u,REQ-1\n")
            self.assertEqual(journal.import_report(other, other_files, IMPORT_CAP, CTX)["status"], 409)
            reader = ImportJournal(path, read_only=True)
            history = reader.history(dict(CTX, snapshotId="old"), size=2)
            self.assertEqual(history["items"][0]["state"], "failed")
            self.assertEqual(history["items"][1]["scopeState"], "history")
            self.assertIsNotNone(history["nextOffset"])
            with self.assertRaises(PermissionError):
                reader.import_report(manifest, files, IMPORT_CAP, CTX)
            self.assertTrue(journal.import_report(manifest, files, IMPORT_CAP, CTX)["replayed"])

    def test_strict_csv_and_numeric_bounds(self):
        manifest, files = make('delay,"unterminated,ns,top.u,REQ-1\n')
        result = adapter.import_report(manifest, files, IMPORT_CAP, CTX, {})
        self.assertEqual(result["diagnostics"][0]["code"], "parse")
        manifest, files = make("delay,1e1000000,ns,top.u,REQ-1\n")
        result = adapter.import_report(manifest, files, IMPORT_CAP, CTX, {})
        self.assertEqual(result["state"], "partial")
        self.assertEqual(result["diagnostics"][0]["detail"], "invalid value")
        self.assertEqual(adapter.convert("NaN", "ns", "ps", adapter.UNITS)["status"], "unknown")

    def test_record_identity_binds_manifest_and_raw_locator(self):
        manifest, files = make("delay,1,ns,top.u,REQ-1\n")
        first = adapter.import_report(manifest, files, IMPORT_CAP, CTX, {})
        second = adapter.import_report(dict(manifest, runId="another"), files, IMPORT_CAP, CTX, {})
        self.assertNotEqual(first["records"][0]["recordRef"], second["records"][0]["recordRef"])

    def test_unknown_tool_cannot_supply_current_metric(self):
        context = dict(scope="top", mode="normal", corner="ss", domain="clk", conditionsDigest="C")
        constraint = dict(metric="slack", profiles=["P"], unit="ns", value=1, operator="<=", **context)
        req = dict(id="REQ", kind="Requirement", edaConstraints=[constraint])
        measurement = dict(requirementId="REQ", metric="slack", method="measured", value=0, unit="ns", **context)
        run = dict(id="R", runId="run", profileId="P", tool=dict(name="unknown", version="1"),
                   edaMeasurements=[measurement])
        model = SimpleNamespace(profile="P", records={"REQ": req}, runs={"R": "current"},
                                by_kind={"Requirement": [req], "EvidenceRun": [run]})
        from sael.integration import eda_workbench_view
        with patch("sael.integration.eda_workbench_view.eda_report.page", return_value={}), \
             patch.object(eda_workbench_view, "_adapter_view", wraps=eda_workbench_view._adapter_view) as build:
            view = workbench_page(model, "REQ")["adapterView"]
            self.assertEqual(workbench_page(model, "REQ", 100)["adapterView"], view)
            self.assertEqual(build.call_count, 1)
            workbench_page(model, None)
            self.assertEqual(build.call_count, 2)
        self.assertEqual(view["acquiredMetrics"], [])
        self.assertEqual(view["missingMetrics"], ["slack"])
        self.assertEqual(view["evidence"][0]["comparisonStatus"], "informational")
