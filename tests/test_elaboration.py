from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread
import unittest
from urllib.request import Request, urlopen
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import elaboration
from source_index import open_source

MACRO_TOP = (
    '`include "defs.svh"\n'
    '`define MK_ARG(n) module n; endmodule\n'
    '`MK_LEAF\n'
    '`MK_ARG(arg_leaf)\n'
    '`MK_EXT\n'
    'module plain; endmodule\n'
    'module top;\n'
    '  leaf u_leaf();\n'
    '  arg_leaf u_arg();\n'
    '  ext u_ext();\n'
    '  plain u_plain();\n'
    'endmodule\n')
MACRO_DEFS = '// shared macros\n`define MK_LEAF \\\n  module leaf; endmodule\n'


def write_macro_project(root, top=MACRO_TOP):
    """Isolated project: a macro from an include, a macro argument, a profile define."""
    for folder in ("rtl", "specs", "verif", ".sael/artifacts"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    files = {"ART-TOP": ("rtl/top.sv", top), "ART-DEFS": ("rtl/defs.svh", MACRO_DEFS)}
    for aid, (path, text) in files.items():
        (root / path).write_bytes(text.encode("utf-8"))
        (root / ".sael/artifacts" / (aid + ".json")).write_text(json.dumps(dict(
            schemaVersion=1, kind="Artifact", id=aid, title=path, revision=1, lifecycle="draft",
            owner="macro-fixture", artifactKind="rtl", path=path,
            contentHash=sha256(text.encode("utf-8")).hexdigest(), profiles=["default"])), encoding="utf-8")
    (root / "sael.project.yaml").write_text(json.dumps(dict(
        schemaVersion=1, projectId="MACRO-SPAN", title="Macro span fixture",
        roots=dict(specs=["specs"], rtl=["rtl"], verif=["verif"], sidecar=".sael"), ignore=[],
        defaultProfile="default", profiles=[dict(
            id="default", topModules=["top"], orderedSources=["rtl/top.sv"], includeDirs=["rtl"],
            defines={"MK_EXT": "module ext; endmodule"}, parameterOverrides={},
            languageMode="systemverilog", toolMode="generic")])), encoding="utf-8")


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

    def assert_macro_rows(self, result):
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        rows = {row["path"]: row for row in result["items"]}
        # Rows written directly in a file stay plain file locations.
        self.assertNotIn("macro", rows["top"])
        self.assertEqual((rows["top.u_plain"]["artifactId"], rows["top.u_plain"]["line"]), ("ART-TOP", 6))
        self.assertNotIn("macro", rows["top.u_plain"])
        # Macro body from an include: the row opens the expansion site in the
        # real file, and the definition stays in the included header.
        leaf = rows["top.u_leaf"]
        self.assertEqual((leaf["artifactId"], leaf["line"]), ("ART-TOP", 3))
        self.assertEqual(leaf["macro"], dict(
            names=["MK_LEAF"], role="macroBody", resolution="resolved",
            expansion=dict(artifactId="ART-TOP", line=3, column=1),
            origin=dict(artifactId="ART-DEFS", line=3, column=10),
            definition=dict(artifactId="ART-DEFS", line=3, column=10)))
        # Macro argument: the name was written at the call site, the module
        # keyword came from the macro body two lines earlier.
        arg = rows["top.u_arg"]["macro"]
        self.assertEqual((arg["role"], arg["resolution"], arg["names"]), ("macroArgument", "resolved", ["MK_ARG"]))
        self.assertEqual(arg["expansion"], dict(artifactId="ART-TOP", line=4, column=1))
        self.assertEqual(arg["origin"], dict(artifactId="ART-TOP", line=4, column=9))
        self.assertEqual(arg["definition"], dict(artifactId="ART-TOP", line=2, column=26))
        # Text from a profile define has no file: unresolved candidate.
        ext = rows["top.u_ext"]
        self.assertEqual((ext["artifactId"], ext["line"]), ("ART-TOP", 5))
        self.assertEqual(ext["macro"], dict(
            names=["MK_EXT"], role="macroBody", resolution="candidate", origin=None, definition=None,
            expansion=dict(artifactId="ART-TOP", line=5, column=1)))

    def test_macro_expansion_and_definition_through_cli(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_macro_project(root)
            process = subprocess.run([sys.executable, str(ROOT / "elaboration.py"), "--project", str(root),
                                      "--profile", "default"], capture_output=True, text=True, timeout=60)
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assert_macro_rows(json.loads(process.stdout))

    def test_macro_rows_through_workbench_api(self):
        import model_loader
        import serve
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_macro_project(root)
            server = SimpleNamespace(project=root, profile=None, server_port=8765,
                                     task_providers=(), task_adapters={})
            state = serve.State(server)
            model = state.publish(model_loader.load(root))

            class Handler(serve.Handler):
                def log_message(self, *_args):
                    pass

            http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            http.project, http.state = state.project, state
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                request = Request(f"http://127.0.0.1:{http.server_port}/api/elaboration/{model.snapshot_id}",
                                  headers={"X-SAEL-Session": state.token})
                with urlopen(request, timeout=60) as response:
                    data = json.loads(response.read())
            finally:
                http.shutdown()
                http.server_close()
                thread.join(timeout=2)
            self.assertEqual(data["snapshotId"], model.snapshot_id)
            self.assert_macro_rows(data)

    def test_nested_macro_keeps_outer_call_site(self):
        source = ("`define INNER module nested; endmodule\n"
                  "`define OUTER `INNER\n"
                  "`OUTER\n"
                  "module top; nested u(); endmodule\n")
        result = elaboration.compile_profile(dict(sources=[dict(id="ART-RTL", text=source)],
            tops=["top"], defines={}, parameters={}))
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        nested = result["items"][1]
        self.assertEqual((nested["artifactId"], nested["line"]), ("ART-RTL", 3))
        self.assertEqual(nested["macro"]["names"], ["INNER", "OUTER"])
        self.assertEqual(nested["macro"]["definition"], dict(artifactId="ART-RTL", line=1, column=22))
        self.assertEqual(nested["macro"]["resolution"], "resolved")

    def test_unresolvable_macro_and_include_are_not_elaborated(self):
        # An undefined macro is reported as a diagnostic, never as a row.
        result = elaboration.compile_profile(dict(sources=[dict(id="ART-RTL", text=
            "`MISSING_LEAF\nmodule top; leaf u(); endmodule\n")], tops=["top"], defines={}, parameters={}))
        self.assertEqual(result["status"], "error")
        self.assertFalse(result["items"])
        self.assertIn("MISSING_LEAF", result["diagnostics"])
        # An include that is not registered in the profile is refused before compilation.
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_macro_project(root)
            (root / "rtl/extra.svh").write_text("`define MK_EXTRA module extra; endmodule\n", encoding="utf-8")
            (root / "rtl/top.sv").write_text('`include "extra.svh"\n' + MACRO_TOP, encoding="utf-8")
            records = {aid: dict(kind="Artifact", path=path, profiles=["default"])
                       for aid, path in (("ART-TOP", "rtl/top.sv"), ("ART-DEFS", "rtl/defs.svh"))}
            profile = dict(orderedSources=["rtl/top.sv"], includeDirs=["rtl"], topModules=["top"],
                           defines={}, parameterOverrides={})
            model = SimpleNamespace(root=root, profile="default", records=records, profiles={"default": profile},
                sources={aid: open_source(root / r["path"]) for aid, r in records.items()})
            with self.assertRaisesRegex(ValueError, "Include must be registered"):
                elaboration.payload(model)


if __name__ == "__main__":
    unittest.main()
