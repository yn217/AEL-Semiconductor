from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import uvm_adapter as uvm
from source_index import open_source


class UvmTests(unittest.TestCase):
    def test_static_structure(self):
        result = uvm.inspect(open_source(ROOT / "tests/fixtures/uvm_example.sv"))
        self.assertEqual(result["parseDiagnostics"], 0)
        self.assertFalse(result["macrosExpanded"])
        classes = {r["name"]: r for r in result["items"] if r["kind"] == "class"}
        self.assertEqual(classes["fifo_driver"]["role"], "uvm_driver")
        self.assertEqual(classes["fifo_seq"]["role"], "uvm_sequence")
        calls = [r for r in result["items"] if r["kind"] == "call"]
        self.assertTrue(any(r["category"] == "config" for r in calls))
        self.assertTrue(any(r["scope"] == "fifo_pkg.fifo_seq.body" and r["category"] == "sequence" for r in calls))
        macro = next(r for r in result["items"] if r.get("arguments") == "(fifo_driver)")
        self.assertEqual(macro["scope"], "fifo_pkg.fifo_driver")
        self.assertEqual(uvm.page(result, kind="covergroup")["total"], 1)
        self.assertEqual(uvm.page(result, search="fifo_driver", kind="class")["total"], 1)

    def test_conditional_and_comments_are_conservative(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.sv"
            path.write_text('// `fake()\n`ifdef ENABLE\nclass child extends uvm_test;\n'
                            '`uvm_component_utils(child)\nendclass\n`endif\n', encoding="utf8")
            result = uvm.inspect(open_source(path))
            self.assertTrue(result["conditional"])
            names = [r["name"] for r in result["items"] if r["kind"] == "macro"]
            self.assertEqual(names, ["uvm_component_utils"])
            child = next(r for r in result["items"] if r["kind"] == "class")
            self.assertEqual(child["span"]["startLine"], 3)


if __name__ == "__main__":
    unittest.main()
