import tempfile
import unittest
from pathlib import Path
from run_contract_preflight import blob, check

class PreflightTests(unittest.TestCase):
    def test_blob(self):
        self.assertEqual(blob(b""), "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")
    def test_cases(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "runner.py").write_bytes(b"runner")
            (root / "input.json").write_bytes(b"{}")
            runner = {"path":"runner.py","blob":blob(b"runner"),
                      "inputs":[{"path":"input.json","blob":blob(b"{}")}]}
            plan = {"runners":[runner]}
            row = check(root, plan)[0]
            self.assertEqual(row["preflight"], "direct_inputs_match")
            self.assertEqual(row["executionStatus"], "not_run")
            self.assertFalse(row["productAcceptance"])
            (root / "input.json").write_bytes(b"changed")
            self.assertIn("blob_mismatch:input.json", check(root, plan)[0]["errors"])
            (root / "input.json").unlink()
            self.assertIn("missing:input.json", check(root, plan)[0]["errors"])
            self.assertIn("duplicate_runner", check(root, {"runners":[runner,runner]})[1]["errors"])
            runner["inputs"] = [{"path":"../escape","blob":blob(b"")}]
            self.assertIn("outside_root:../escape", check(root, plan)[0]["errors"])

if __name__ == "__main__":
    unittest.main()
