from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import elaboration
from source_index import open_source


class ElaborationTests(unittest.TestCase):
    def test_registered_include_and_source_location(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "rtl").mkdir()
            (root / "rtl/top.sv").write_text('`include "leaf.svh"\nmodule top; leaf u(); endmodule\n', encoding="utf-8")
            (root / "rtl/leaf.svh").write_text("module leaf; endmodule\n", encoding="utf-8")
            records = {aid: dict(kind="Artifact", path=path, profiles=["default"])
                       for aid, path in (("ART-TOP", "rtl/top.sv"), ("ART-LEAF", "rtl/leaf.svh"))}
            profile = dict(orderedSources=["rtl/top.sv"], includeDirs=[], topModules=["top"],
                           defines={}, parameterOverrides={})
            model = SimpleNamespace(root=root, profile="default", records=records, profiles={"default": profile},
                sources={aid: open_source(root / r["path"]) for aid, r in records.items()})
            result = elaboration.compile_profile(elaboration.payload(model))
            self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
            self.assertEqual([r["artifactId"] for r in result["items"]], ["ART-TOP", "ART-LEAF"])
            del model.sources["ART-LEAF"]
            with self.assertRaises(ValueError):
                elaboration.payload(model)

    def test_cwd_relative_slang_filename_maps_to_the_same_artifact_key(self):
        # pyslang reports a CWD-relative name when the staged file shares the CWD's drive.
        absolute = Path("sub") / "x.sv"
        self.assertEqual(elaboration._key(absolute), elaboration._key(absolute.resolve()))
        self.assertEqual(elaboration._key(Path("sub") / ".." / "sub" / "x.sv"), elaboration._key(absolute))

    def test_generate_parameters_and_defines(self):
        source = """
module leaf #(parameter W=1)(input logic [W-1:0] d); endmodule
module top #(parameter N=1)();
  for(genvar i=0;i<N;i++) begin:g
    leaf #(.W(i+`BASE)) u();
  end
endmodule
"""
        result = elaboration.compile_profile(dict(sources=[dict(id="ART-RTL", text=source)],
            tops=["top"], defines={"BASE": "2"}, parameters={"N": "3"}))
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        leaves = [row for row in result["items"] if row["module"] == "leaf"]
        self.assertEqual([row["path"] for row in leaves], ["top.g[0].u", "top.g[1].u", "top.g[2].u"])
        self.assertEqual([row["parameters"]["W"] for row in leaves], ["2", "3", "4"])
        self.assertEqual(leaves[2]["artifactId"], "ART-RTL")

    def test_invalid_design_is_not_reported_as_elaborated(self):
        result = elaboration.compile_profile(dict(sources=[dict(id="ART-RTL", text="module top; missing u(); endmodule")],
            tops=["top"], defines={}, parameters={}))
        self.assertEqual(result["status"], "error")
        self.assertFalse(result["items"])


if __name__ == "__main__":
    unittest.main()
