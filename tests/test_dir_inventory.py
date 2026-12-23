"""DIR-01: the migration ledger must cover every file of the pinned base tree exactly once."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import dir_inventory as di


class DirInventoryTest(unittest.TestCase):
    def test_ledger_matches_base_tree_without_collision(self):
        self.assertEqual(di.check(), [])

    def test_summary_is_consistent(self):
        led = json.loads(Path(di.LEDGER).read_text(encoding="utf-8"))
        self.assertEqual(led["summary"]["files"], len(led["entries"]))
        holds = [e for e in led["entries"] if e["category"] == "unclassified-hold"]
        self.assertEqual(led["summary"]["hold"], len(holds))
        self.assertTrue(all(e["hold_reason"] for e in holds))

    def test_detects_collision_and_missing(self):
        import tempfile

        led = json.loads(Path(di.LEDGER).read_text(encoding="utf-8"))
        led["entries"][1]["new_path"] = led["entries"][0]["new_path"]
        del led["entries"][5]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "l.json"
            p.write_text(json.dumps(led), encoding="utf-8")
            errs = di.check(str(p))
        self.assertTrue(any("collision" in e for e in errs))
        self.assertTrue(any("mismatch" in e for e in errs))


MAIN_SHA = "4411e8ff05adb6b43feca1b409d19fe9064c3524"


class CurrentMainTest(unittest.TestCase):
    def setUp(self):
        self.led = json.loads(Path(di.LEDGER).read_text(encoding="utf-8"))

    def test_base_is_current_main(self):
        self.assertEqual(self.led["base_sha"], MAIN_SHA)

    def test_every_main_file_maps_once_with_no_collision_or_unclassified(self):
        files = di.tree(MAIN_SHA)
        olds = [e["old_path"] for e in self.led["entries"]]
        self.assertEqual(len(olds), len(set(olds)))
        self.assertEqual(set(olds), set(files))
        news = [e["new_path"] for e in self.led["entries"]]
        self.assertEqual(len(news), len(set(news)))
        self.assertTrue(all(e["category"] for e in self.led["entries"]))
        self.assertEqual(self.led["summary"]["hold"], 0)

    def test_unassigned_owner_has_stated_reason(self):
        self.assertTrue(self.led["owner_policy"])
        led = dict(self.led)
        led.pop("owner_policy")
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "l.json"
            p.write_text(json.dumps(led), encoding="utf-8")
            errs = di.check(str(p))
        self.assertTrue(any("owner" in e for e in errs))

    def test_baseline_record_is_valid_and_not_faked(self):
        self.assertEqual(di.check_baseline(self.led), [])

    def test_baseline_rejects_bad_records(self):
        import tempfile

        def run(rec):
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "b.json"
                p.write_text(json.dumps(rec), encoding="utf-8")
                return di.check_baseline(self.led, str(p))

        sha = self.led["base_sha"]
        self.assertTrue(run({"base_sha": sha, "status": "not-run"}))
        self.assertTrue(run({"base_sha": "0" * 40, "status": "not-run", "not_run_reason": "x"}))
        self.assertTrue(run({"base_sha": sha, "status": "pass"}))
        self.assertTrue(
            run({"base_sha": sha, "status": "pass", "command": "c", "total": 2, "passed": 1, "failed": 1})
        )
        self.assertEqual(
            run({"base_sha": sha, "status": "pass", "command": "c", "total": 2, "passed": 2, "failed": 0}),
            [],
        )
        self.assertTrue(di.check_baseline(self.led, "/nonexistent/b.json"))


if __name__ == "__main__":
    unittest.main()
