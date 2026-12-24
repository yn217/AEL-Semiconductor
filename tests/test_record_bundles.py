import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from generate_scale_project import generate
import model_loader


class RecordBundleTest(unittest.TestCase):
    def test_small_bundle_chunks_use_process_pool(self):
        from unittest.mock import Mock
        pool = Mock()
        with patch.object(model_loader, "validate_bundle_chunk") as local:
            model_loader.validate_bundle_members([{}] * 100, pool, lambda: None)
            pool.submit.assert_called_once_with(local, [{}] * 100, 0)
        local.assert_not_called()

    def test_validation_window_submits_before_waiting(self):
        events = []

        class Pool:
            def submit(self, fn, chunk, position):
                events.append(("submit", position))

                class Job:
                    def result(self):
                        events.append(("result", position))

                return Job()

        with patch.object(model_loader, "validate_bundle_chunk") as local:
            model_loader.validate_bundle_members([{}] * 513, Pool(), lambda: None)
        self.assertEqual(events[:4], [("submit", n) for n in (0, 128, 256, 384)])
        self.assertEqual(events[4:], [("result", n) for n in (0, 128, 256, 384)])
        self.assertEqual(local.call_args.args[1], 512)

    def test_validation_window_falls_back_after_pool_failure(self):
        from concurrent.futures.process import BrokenProcessPool

        class Pool:
            def submit(self, *args):
                raise BrokenProcessPool()

        with patch.object(model_loader, "validate_bundle_chunk") as local:
            model_loader.validate_bundle_members([{}] * 129, Pool(), lambda: None)
        self.assertEqual([call.args[1] for call in local.call_args_list], [0, 128])

    def test_parallel_individual_records_preserve_diagnostics(self):
        with TemporaryDirectory() as tmp:
            project = generate(Path(tmp) / "project", 26, 200, 10)
            valid = model_loader.load(project)
            self.assertFalse(valid.fatal, valid.diagnostics)
            self.assertEqual(len(valid.resolved), 156)
            path = next((project / ".sael" / "anchors").glob("*.json"))
            record = json.loads(path.read_text(encoding="utf8"))
            record.pop("id")
            path.write_text(json.dumps(record), encoding="utf8")
            invalid = model_loader.load(project)
            self.assertTrue(invalid.fatal)
            self.assertTrue(any(d["ruleId"] == "SCH-001" for d in invalid.diagnostics))

    def test_parallel_bundle_validation_rejects_invalid_member(self):
        with TemporaryDirectory() as tmp:
            project = generate(Path(tmp) / "project", 26, 200, 10, bundle_size=500)
            valid = model_loader.load(project, allow_bundles=True)
            self.assertFalse(valid.fatal, valid.diagnostics)
            path = next((project / ".sael" / "anchors").glob("*.json"))
            bundle = json.loads(path.read_text(encoding="utf8"))
            bundle["records"][129].pop("id")
            path.write_text(json.dumps(bundle), encoding="utf8")
            invalid = model_loader.load(project, allow_bundles=True)
            self.assertTrue(invalid.fatal)
            self.assertTrue(any("records[129]" in d["message"] for d in invalid.diagnostics))

    def test_bundle_opt_in_requires_boolean(self):
        with self.assertRaisesRegex(ValueError, "allow_bundles must be boolean"):
            model_loader.load("unused", allow_bundles="false")

    def test_default_rejects_bundle_even_after_opt_in_snapshot(self):
        with TemporaryDirectory() as tmp:
            root = generate(Path(tmp) / "project", 3, 30, 10, bundle_size=500)
            extended = model_loader.load(root, allow_bundles=True)
            strict = model_loader.load(root, previous=extended)
            self.assertTrue(strict.fatal)
            self.assertTrue(any("allow_bundles" in d["message"] for d in strict.diagnostics))

    def test_bundle_and_individual_have_same_records(self):
        with TemporaryDirectory() as tmp:
            bundled = generate(Path(tmp) / "bundled", 3, 30, 10, bundle_size=500)
            individual = generate(Path(tmp) / "individual", 3, 30, 10, bundle_size=0)
            a, b = model_loader.load(bundled, allow_bundles=True), model_loader.load(individual)
            self.assertFalse(a.fatal, a.diagnostics)
            self.assertFalse(b.fatal, b.diagnostics)
            self.assertEqual(a.records, b.records)
            self.assertEqual(a.resolved, b.resolved)
            from workbench_scale import run
            report = run(bundled, samples=2, allow_bundles=True)
            self.assertEqual(report["requirements"], 3)

    def test_incremental_bundle_edit_matches_full_load(self):
        with TemporaryDirectory() as tmp:
            root = generate(Path(tmp) / "project", 3, 30, 10, bundle_size=500)
            initial = model_loader.load(root, allow_bundles=True)
            path = next((root / ".sael/requirements").glob("BUNDLE-*.json"))
            bundle = json.loads(path.read_text(encoding="utf8"))
            rid = bundle["records"][0]["id"]
            bundle["records"][0]["title"] = "Updated title"
            path.write_text(json.dumps(bundle), encoding="utf8")
            warm = model_loader.load(root, previous=initial, verify=True, allow_bundles=True)
            fresh = model_loader.load(root, full=True, allow_bundles=True)
            self.assertFalse(warm.fatal, warm.diagnostics)
            self.assertEqual(warm.records, fresh.records)
            self.assertEqual(warm.snapshot_id, fresh.snapshot_id)
            self.assertEqual(warm.records[rid]["title"], "Updated title")
            self.assertNotEqual(initial.records[rid]["title"], "Updated title")

    def test_invalid_member_rejects_entire_bundle(self):
        with TemporaryDirectory() as tmp:
            root = generate(Path(tmp) / "project", 3, 30, 10, bundle_size=500)
            path = next((root / ".sael/requirements").glob("BUNDLE-*.json"))
            bundle = json.loads(path.read_text(encoding="utf8"))
            bundle["records"].append(None)
            path.write_text(json.dumps(bundle), encoding="utf8")
            model = model_loader.load(root, allow_bundles=True)
            self.assertTrue(model.fatal)
            self.assertFalse(model.by_kind.get("Requirement"))
            self.assertTrue(any(d["ruleId"] == "SCH-001" and "records[3]" in d["message"]
                                for d in model.diagnostics))

    def test_duplicate_across_bundle_and_file(self):
        with TemporaryDirectory() as tmp:
            root = generate(Path(tmp) / "project", 3, 30, 10, bundle_size=500)
            path = next((root / ".sael/requirements").glob("BUNDLE-*.json"))
            record = json.loads(path.read_text(encoding="utf8"))["records"][0]
            (root / ".sael/duplicate.json").write_text(json.dumps(record), encoding="utf8")
            model = model_loader.load(root, allow_bundles=True)
            self.assertNotIn(record["id"], model.records)
            self.assertTrue(any(d["ruleId"] == "ID-001" for d in model.diagnostics))


if __name__ == "__main__":
    unittest.main()
