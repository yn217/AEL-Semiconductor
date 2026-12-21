from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import rtl_diff
import source_index


@unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt for L1")
class RtlDiffTest(unittest.TestCase):
    def test_partition_iterator_defers_later_units(self):
        index = SimpleNamespace(parseLevel="L1-selective")
        with patch.object(rtl_diff.sv_adapter, "named_design_units", return_value={"a": [1], "b": [2]}), \
             patch.object(rtl_diff.sv_adapter, "parse_module", return_value=index) as parse, \
             patch.object(rtl_diff, "compare_nodes", return_value=[{"kind": "replace"}]):
            changes = rtl_diff.compare_partitioned(object(), object())
            self.assertEqual(next(changes), {"kind": "replace"})
            self.assertEqual(parse.call_count, 2)
            self.assertEqual(list(changes), [{"kind": "replace"}])
            self.assertEqual(parse.call_count, 4)

    def test_partitioned_comparison_detects_changed_added_and_removed_units(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            git("init")
            path = root / "units.sv"
            path.write_text("module a(input logic x, output logic y); assign y = x; endmodule\n"
                            "module b(input logic x, output logic y); assign y = x; endmodule\n", encoding="utf8")
            git("add", "units.sv")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
            path.write_text("module a(input logic x, output logic y); assign y = ~x; endmodule\n"
                            "module c(input logic x, output logic y); assign y = x; endmodule\n", encoding="utf8")
            model = SimpleNamespace(records={"ART": {"artifactKind": "rtl", "path": "units.sv"}},
                                    sources={"ART": source_index.open_source(path)})
            with patch.object(rtl_diff.sv_adapter, "MAX_BYTES", 64):
                result = rtl_diff.compare(model, root, "ART", "HEAD")
            self.assertEqual(result["scope"], "named_design_units")
            assignments = [c for c in result["changes"] if c["nodeKind"] == "ContinuousAssign"]
            self.assertEqual({c["kind"] for c in assignments}, {"replace", "remove", "add"})

    def test_git_syntax_changes_and_comment_only(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            git("init")
            path = root / "fifo.sv"
            original = "module fifo(input logic a, output logic b);\nassign b = a;\nendmodule\n"
            path.write_text(original, encoding="utf8")
            git("add", "fifo.sv")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
            def model():
                return SimpleNamespace(records={"ART": {"artifactKind": "rtl", "path": "fifo.sv"}},
                                       sources={"ART": source_index.open_source(path)})
            path.write_text("// moved\n" + original, encoding="utf8")
            self.assertEqual(rtl_diff.compare(model(), root, "ART", "HEAD")["total"], 0)
            path.write_text(original.replace("b = a", "b = ~a"), encoding="utf8")
            diff = rtl_diff.compare(model(), root, "ART", "HEAD")
            change = next(c for c in diff["changes"] if c["nodeKind"] == "ContinuousAssign")
            self.assertEqual(change["kind"], "replace")
            self.assertNotEqual(change["old"][0]["fingerprint"], change["new"][0]["fingerprint"])

    def test_write_condition_inversion_is_syntax_candidate(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            before, after = root / "before.sv", root / "after.sv"
            source = "module fifo(input logic wr_en, full, output logic wr_accept);\nassign wr_accept = wr_en && !full;\nendmodule\n"
            before.write_text(source, encoding="utf8")
            after.write_text(source.replace("!full", "full"), encoding="utf8")
            indexes = [rtl_diff.sv_adapter.parse(source_index.open_source(p)) for p in (before, after)]
            self.assertTrue(all(i.parseLevel == "L1" for i in indexes))
            changes = rtl_diff.compare_nodes(*indexes)
            self.assertTrue(any(c["kind"] == "replace" and c["nodeKind"] == "ContinuousAssign"
                                and c["symbol"].endswith("wr_accept") for c in changes), changes)

    def test_incomplete_syntax_is_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            git("init")
            path = root / "fifo.sv"
            path.write_text("module fifo; endmodule\n", encoding="utf8")
            git("add", "fifo.sv")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
            path.write_text("`include \"external.svh\"\nmodule fifo; endmodule\n", encoding="utf8")
            model = SimpleNamespace(records={"ART": {"artifactKind": "rtl", "path": "fifo.sv"}},
                                    sources={"ART": source_index.open_source(path)})
            with self.assertRaises(ValueError):
                rtl_diff.compare(model, root, "ART", "HEAD")


if __name__ == "__main__":
    unittest.main()
