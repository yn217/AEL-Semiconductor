"""DIR-06: moved reference algorithms / candidate test keep IDs, skip state and content; ledger agrees."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import test_inventory as ti  # noqa: E402

LEDGER = json.loads((ROOT / "inventory" / "dir06-test-moves.json").read_text(encoding="utf-8"))
ENTRIES = LEDGER["entries"]
TESTS = ROOT / "tests"


def sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def snap(files):
    return {"files": files}


def entry(ids, skip=0, h="h"):
    return {"category": "unit", "sha256": h, "ids": ids, "skip_markers": skip}


class LedgerMatchesDisk(unittest.TestCase):
    def test_followup_batch_preserves_collection(self):
        from tools.dir06_batch_check import check
        self.assertEqual(check(), [])

    def test_old_gone_new_present(self):
        for e in ENTRIES:
            self.assertFalse((TESTS / e["old_path"]).exists(), e["old_path"])
            self.assertTrue((TESTS / e["new_path"]).is_file(), e["new_path"])

    def test_content_hash_recorded(self):
        for e in ENTRIES:
            self.assertEqual(sha(TESTS / e["new_path"]), e["sha256_after"], e["new_path"])
            self.assertEqual(e["content_changed"], e["sha256_before"] != e["sha256_after"])

    def test_only_one_file_was_edited_in_place_of_move(self):
        changed = [e["new_path"] for e in ENTRIES if e["content_changed"]]
        self.assertEqual(changed, ["contract/candidates/test_workflow_scenarios_candidate.py"])

    def test_ids_and_skip_state_preserved(self):
        files = ti.collect()
        for e in ENTRIES:
            now = files[e["new_path"]]
            self.assertEqual(len(now["ids"]), e["test_ids"], e["new_path"])
            self.assertEqual(now["skip_markers"], e["skip_markers"], e["new_path"])

    def test_evidence_and_examples_untouched(self):
        for e in ENTRIES:
            self.assertFalse(e["old_path"].startswith(("evidence", "examples")))
            self.assertFalse(e["new_path"].startswith(("evidence", "examples")))
        self.assertTrue((ROOT / "evidence").is_dir())
        self.assertTrue((ROOT / "examples").is_dir())
        self.assertTrue((TESTS / "evidence" / "plugin-host-fake-result.json").is_file())
        self.assertFalse(any(e["old_path"].startswith("evidence/") or e["new_path"].startswith("evidence/")
                             for e in ENTRIES))

    def test_ledger_snapshot_totals_keep_test_ids(self):
        self.assertEqual(LEDGER["before_snapshot"]["test_ids"], LEDGER["after_snapshot"]["test_ids"])
        self.assertEqual(LEDGER["before_snapshot"]["skip_markers"], LEDGER["after_snapshot"]["skip_markers"])


class ReferenceAndCandidateSeparation(unittest.TestCase):
    def test_reference_algorithms_live_under_reference(self):
        for name in ("async_fifo_oracle.py", "l2_mshr_oracle.py", "noc_credit_oracle.py", "l2_mshr_dut_model.py"):
            self.assertTrue((TESTS / "reference" / name).is_file(), name)
            self.assertFalse((TESTS / name).exists(), name)

    def test_reference_modules_import(self):
        sys.path.insert(0, str(TESTS / "reference"))
        try:
            import async_fifo_oracle, l2_mshr_oracle  # noqa: F401
        finally:
            sys.path.remove(str(TESTS / "reference"))

    def test_category_follows_directory(self):
        self.assertEqual(ti.category(Path("reference/async_fifo_oracle.py")), "reference")
        self.assertEqual(ti.category(Path("contract/candidates/test_x.py")), "contract")
        self.assertEqual(ti.category(Path("test_async_fifo_oracle.py")), "oracles")

    def test_candidate_vectors_are_not_in_executed_test_dirs_and_are_unapproved(self):
        data = json.loads((TESTS / "contracts" / "workflow-scenarios-candidate.json").read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "candidate-not-approved")
        cand = [e for e in ENTRIES if e["status"] == "candidate"]
        self.assertTrue(cand)
        for e in cand:
            self.assertTrue(e["new_path"].startswith("contract/candidates/"))
        for e in ENTRIES:
            if e["status"] == "official":
                self.assertFalse(e["new_path"].startswith("contract/candidates/"))

    def test_candidate_test_is_discovered_and_passes(self):
        suite = unittest.TestLoader().discover(str(TESTS / "contract" / "candidates"),
                                               pattern="test_workflow_scenarios_candidate.py",
                                               top_level_dir=str(TESTS / "contract" / "candidates"))
        with open(Path(tempfile.gettempdir()) / "dir06.log", "w") as log:
            result = unittest.TextTestRunner(stream=log).run(suite)
        self.assertEqual(result.testsRun, 3)
        self.assertTrue(result.wasSuccessful())


class CompareWithLedger(unittest.TestCase):
    def run_compare(self, before, after, moves):
        with tempfile.TemporaryDirectory() as d:
            b, a = Path(d) / "b.json", Path(d) / "a.json"
            b.write_text(json.dumps(snap(before)), encoding="utf-8")
            a.write_text(json.dumps(snap(after)), encoding="utf-8")
            return ti.compare(str(b), str(a), moves)

    def test_move_with_edit_is_ok_through_ledger(self):
        self.assertEqual(self.run_compare({"a.py": entry(["t1", "t2"])},
                                          {"x/a.py": entry(["t1", "t2"], h="h2")}, {"a.py": "x/a.py"}), 0)

    def test_move_with_edit_without_ledger_is_missing(self):
        self.assertEqual(self.run_compare({"a.py": entry(["t1"])}, {"x/a.py": entry(["t1"], h="h2")}, {}), 1)

    def test_lost_id_detected(self):
        self.assertEqual(self.run_compare({"a.py": entry(["t1", "t2"])},
                                          {"x/a.py": entry(["t1"], h="h2")}, {"a.py": "x/a.py"}), 1)

    def test_skip_change_detected(self):
        self.assertEqual(self.run_compare({"a.py": entry(["t1"], skip=1)},
                                          {"x/a.py": entry(["t1"], skip=0, h="h2")}, {"a.py": "x/a.py"}), 1)

    def test_ledger_target_missing_detected(self):
        self.assertEqual(self.run_compare({"a.py": entry(["t1"])}, {}, {"a.py": "x/a.py"}), 1)


if __name__ == "__main__":
    unittest.main()
