import sys
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import elaboration
import elaborated_design
import source_index
import sv_macros


class MacroProvenanceTest(unittest.TestCase):
    def test_nested_repeated_calls_keep_distinct_file_invocations(self):
        top = '`include "defs.svh"\nmodule top; wire [`OUTER-1:0] a; wire [`OUTER-1:0] b; endmodule\n'
        header = '`define INNER 8\n`define OUTER `INNER\n'
        result = elaboration.compile_profile(dict(
            sources=[dict(id="TOP", path="top.sv", text=top)],
            includes=[dict(id="HEADER", path="defs.svh", text=header)],
            hasIncludes=True, includeDirs=[], tops=["top"], defines={}, parameters={}))
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        tokens = result["macroProvenance"]["tokens"]
        calls = [t for t in tokens if t["name"] == "OUTER"]
        self.assertEqual([t["invocation"]["startColumn"] for t in calls], [19, 40])
        for token in calls:
            self.assertEqual(token["invocation"]["artifactId"], "TOP")
            self.assertEqual(token["origin"], dict(artifactId="HEADER", startLine=1,
                startColumn=15, endLine=1, endColumn=16))

    def test_registered_include_keeps_invocation_and_definition_separate(self):
        data = dict(
            sources=[dict(id="TOP", path="rtl/top.sv",
                          text='`include "width.svh"\nmodule top; wire [`WIDTH-1:0] x; endmodule\n')],
            includes=[dict(id="HEADER", path="rtl/width.svh", text="`define WIDTH 8\n")],
            hasIncludes=True, includeDirs=[], tops=["top"], defines={}, parameters={},
            includeEdges={"TOP": ["HEADER"]})
        result = elaboration.compile_profile(data)
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        provenance = result["macroProvenance"]
        self.assertFalse(provenance["truncated"])
        token = next(t for t in provenance["tokens"] if t["name"] == "WIDTH")
        self.assertEqual(token["invocation"]["artifactId"], "TOP")
        self.assertEqual(token["invocation"]["startLine"], 2)
        self.assertEqual(token["origin"]["artifactId"], "HEADER")
        self.assertEqual(token["origin"]["startLine"], 1)
        self.assertEqual({r["stage"]: r["state"] for r in elaborated_design.stage_report(result)}[2], "done")

    def test_profile_define_has_no_invented_source_span(self):
        data = dict(sources=[dict(id="TOP", path="top.sv",
                                  text="module top; wire [`WIDTH-1:0] x; endmodule\n")],
                    includes=[], hasIncludes=False, includeDirs=[], tops=["top"], defines={"WIDTH": "8"}, parameters={})
        result = elaboration.compile_profile(data)
        token = next(t for t in result["macroProvenance"]["tokens"] if t["name"] == "WIDTH")
        self.assertIsNone(token["origin"])
        self.assertEqual({r["stage"]: r["state"] for r in elaborated_design.stage_report(result)}[2], "partial")

    def test_staging_rejects_unregistered_and_unsafe_includes(self):
        for directive in ('`include "../outside.svh"', '`include "/etc/passwd"',
                          '`include "missing.svh"', '`include `FILE'):
            with self.subTest(directive=directive), self.assertRaises(ValueError):
                elaboration.validate_staged_includes({"top.sv": directive}, [])

    def test_navigation_uses_compiler_provenance_after_elaboration(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            top = '`include "width.svh"\nmodule top; wire [`WIDTH-1:0] x; endmodule\n'
            header = "`define WIDTH 8\n"
            (root / "top.sv").write_text(top, encoding="utf8")
            (root / "width.svh").write_text(header, encoding="utf8")
            data = dict(sources=[dict(id="TOP", path="top.sv", text=top)],
                        includes=[dict(id="HEADER", path="width.svh", text=header)],
                        hasIncludes=True, includeDirs=[], tops=["top"], defines={}, parameters={})
            result = elaboration.compile_profile(data)
            model = SimpleNamespace(sources={"TOP": source_index.open_source(root / "top.sv"),
                                             "HEADER": source_index.open_source(root / "width.svh")},
                                    elaboration_result=result)
            found, target = sv_macros.definition(model, "TOP", 2, 19)
            self.assertTrue(found)
            self.assertEqual(target["kind"], "macro-expanded-source")
            self.assertEqual(target["artifactId"], "HEADER")
            self.assertEqual(target["span"]["startColumn"], 15)
            tokens = result["macroProvenance"]["tokens"]
            token = next(t for t in tokens if t["name"] == "WIDTH" and t["origin"])
            extra = dict(token, origin=dict(token["origin"], startColumn=16, endColumn=17))
            model.elaboration_result = dict(result, macroProvenance=dict(
                result["macroProvenance"], tokens=[*tokens, extra]))
            found, multiple = sv_macros.definition(model, "TOP", 2, 19)
            self.assertTrue(found)
            self.assertEqual(len(multiple["origins"]), 2)
            self.assertNotIn("span", multiple)
