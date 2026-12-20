from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread
import unittest
from urllib.request import Request, urlopen
import unittest.mock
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

    def _elaborate_fixture(self, relative="rtl/width_instances.sv", top="top", text=None):
        root = ROOT / "examples" / "analysis_fixture"
        with TemporaryDirectory() as tmp:
            path = root / relative
            if text is not None:
                path = Path(tmp) / "x.sv"
                path.write_text(text, encoding="utf-8")
            records = {"ART-W": dict(kind="Artifact", path=relative, profiles=["default"])}
            profile = dict(orderedSources=[relative], includeDirs=[], topModules=[top],
                           defines={}, parameterOverrides={})
            model = SimpleNamespace(root=root if text is None else Path(tmp), profile="default", records=records,
                                    profiles={"default": profile}, sources={"ART-W": open_source(path)})
            if text is not None:
                (Path(tmp) / relative).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / relative).write_text(text, encoding="utf-8")
            return elaboration.compile_profile(elaboration.payload(model))

    def test_same_definition_with_different_parameters_is_identified_by_width(self):
        # L01 (#172, AT-029 / ELAB-D01 / ELAB-D10): width 8 and 16 instances stay distinct, one module definition.
        result = self._elaborate_fixture()
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        items = {row["path"]: row for row in result["items"]}
        self.assertEqual(set(items), {"top", "top.u8", "top.u16"})
        self.assertEqual({items["top.u8"]["module"], items["top.u16"]["module"]}, {"width_leaf"})
        self.assertEqual(items["top.u8"]["parameters"], {"WIDTH": "8"})
        self.assertEqual(items["top.u16"]["parameters"], {"WIDTH": "16"})
        for path, width in (("top.u8", 8), ("top.u16", 16)):
            ports = {p["name"]: p["type"] for p in items[path]["ports"]}
            self.assertEqual(ports, {"a": f"logic[{width - 1}:0]", "y": f"logic[{width - 1}:0]"})
        self.assertEqual(items["top.u8"]["parent"], "top")
        self.assertEqual(items["top.u8"]["line"], items["top.u16"]["line"])  # one shared definition site

    def test_unsupported_or_invalid_source_is_not_reported_as_success(self):
        result = self._elaborate_fixture(relative="rtl/bad.sv", text="module top; width_leaf u(); endmodule\n")
        self.assertNotEqual(result["status"], "elaborated")
        self.assertEqual(result["items"], [])
        result = self._elaborate_fixture(relative="rtl/bad2.sv", text="module top(; endmodule\n")
        self.assertNotEqual(result["status"], "elaborated")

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


def _model(root, files, profile):
    records = {"ART-" + str(i): dict(kind="Artifact", path=path, profiles=["default"])
               for i, path in enumerate(files)}
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    records = {"ART-" + str(i): dict(kind="Artifact", path=path, profiles=["default"])
               for i, path in enumerate(files)}
    return SimpleNamespace(root=root, profile="default", records=records, profiles={"default": profile},
                           sources={aid: open_source(root / r["path"]) for aid, r in records.items()})


class ElaborationConfigTests(unittest.TestCase):
    PROFILE = dict(orderedSources=["rtl/top.sv"], includeDirs=[], topModules=["top"], defines={}, parameterOverrides={})

    def digest(self, text, **changes):
        with TemporaryDirectory() as tmp:
            model = _model(Path(tmp), {"rtl/top.sv": text}, dict(self.PROFILE, **changes))
            return elaboration.config_digest(elaboration.payload(model))

    def test_config_digest_follows_every_selecting_input(self):
        base = "module top #(parameter W=1); endmodule\n"
        same = self.digest(base)
        self.assertEqual(same, self.digest(base))
        for name, other in (("source text", self.digest(base + "// x\n")),
                            ("define", self.digest(base, defines={"A": "1"})),
                            ("parameter override", self.digest(base, parameterOverrides={"W": "2"})),
                            ("include dir", self.digest(base, includeDirs=["inc"])),
                            ("top", self.digest(base, topModules=["other"]))):
            with self.subTest(name):
                self.assertNotEqual(same, other)

    def test_unresolved_references_are_listed_apart_from_other_errors(self):
        text = "module top; missing_mod u(); import nopkg::*; wire w = 1'b0 +; endmodule\n"
        with TemporaryDirectory() as tmp:
            model = _model(Path(tmp), {"rtl/top.sv": text}, self.PROFILE)
            result = elaboration.compile_profile(elaboration.payload(model))
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["items"], [])
        found = {(u["kind"], u["name"]) for u in result["unresolved"]}
        self.assertIn(("module", "missing_mod"), found)
        self.assertIn(("package", "nopkg"), found)
        self.assertTrue(all(u["line"] == 1 and u["file"] for u in result["unresolved"]))
        self.assertGreaterEqual(result["errorCount"], len(result["unresolved"]))

    def test_unresolved_file_is_a_source_id_even_when_includes_are_staged(self):
        files = {"rtl/top.sv": '`include "leaf.svh"\nmodule top; missing_mod u(); endmodule\n',
                 "rtl/leaf.svh": "// leaf\n"}
        with TemporaryDirectory() as tmp:
            model = _model(Path(tmp), files, self.PROFILE)
            data = elaboration.payload(model)
            result = elaboration.compile_profile(data)
        self.assertEqual(result["status"], "error")
        files_seen = {u["file"] for u in result["unresolved"]}
        self.assertEqual(files_seen, {"ART-0"})
        self.assertNotIn("sael-elab", repr(result["unresolved"]))
        self.assertIn("errorsTruncated", result)

    def test_digest_depends_on_source_order_and_include_content(self):
        def digest(order, leaf):
            files = {"rtl/a.sv": "module a; endmodule\n", "rtl/b.sv": '`include "leaf.svh"\nmodule b; endmodule\n',
                     "rtl/leaf.svh": leaf}
            with TemporaryDirectory() as tmp:
                model = _model(Path(tmp), files, dict(self.PROFILE, orderedSources=order, topModules=["a"]))
                return elaboration.config_digest(elaboration.payload(model))
        base = digest(["rtl/a.sv", "rtl/b.sv"], "// one\n")
        self.assertNotEqual(base, digest(["rtl/b.sv", "rtl/a.sv"], "// one\n"))
        self.assertNotEqual(base, digest(["rtl/a.sv", "rtl/b.sv"], "// two\n"))
        self.assertEqual(base, digest(["rtl/a.sv", "rtl/b.sv"], "// one\n"))

    def test_unselected_generate_branches_are_listed_apart_from_instances(self):
        text = ("module leaf; endmodule\n"
                "module top #(parameter N=3, parameter SEL=0);\n"
                " genvar i;\n for (i=0;i<N;i++) begin: g leaf u(); end\n"
                " if (SEL) begin: on leaf a(); end else begin: off leaf b(); end\n"
                " case (N) 2: begin: c2 leaf x(); end 3: begin: c3 leaf y(); end endcase\n"
                "endmodule\n")
        def run(**overrides):
            with TemporaryDirectory() as tmp:
                model = _model(Path(tmp), {"rtl/top.sv": text}, dict(self.PROFILE, parameterOverrides=overrides))
                return elaboration.compile_profile(elaboration.payload(model))
        base = run()
        self.assertEqual(base["status"], "elaborated", base.get("diagnostics"))
        modules = [i["path"] for i in base["items"]]
        self.assertEqual(sum(p.endswith(".u") for p in modules), 3)
        self.assertEqual({u["name"] for u in base["unselected"]}, {"on", "c2"})
        self.assertTrue(all(u["parent"] == "top" and u["line"] for u in base["unselected"]))
        self.assertFalse(any(p.endswith((".a", ".x")) for p in modules))
        flipped = run(SEL="1", N="2")
        self.assertEqual({u["name"] for u in flipped["unselected"]}, {"off", "c3"})
        self.assertEqual(sum(i["path"].endswith(".u") for i in flipped["items"]), 2)

    def test_unselected_branches_carry_their_iteration_and_nesting_path(self):
        text = ("module leaf; endmodule\nmodule top; genvar i;\n"
                " for (i=0;i<2;i++) begin: g if (i==0) begin: z leaf a(); end else begin: nz leaf b(); end end\n"
                " begin: o if (0) begin: inner leaf c(); end end\nendmodule\n")
        with TemporaryDirectory() as tmp:
            model = _model(Path(tmp), {"rtl/top.sv": text}, self.PROFILE)
            result = elaboration.compile_profile(elaboration.payload(model))
        self.assertEqual({u["path"] for u in result["unselected"]},
                         {"top.g[0].nz", "top.g[1].z", "top.o.inner"})
        self.assertFalse(result["unselectedTruncated"])
        self.assertIn("top.g[0].z.a", {i["path"] for i in result["items"]})

    def test_unresolved_package_gives_a_partial_hierarchy_but_unknown_module_does_not(self):
        def run(text):
            with TemporaryDirectory() as tmp:
                model = _model(Path(tmp), {"rtl/top.sv": text}, self.PROFILE)
                return elaboration.compile_profile(elaboration.payload(model))
        partial = run("module leaf; endmodule\nmodule top; import nopkg::*; leaf u(); endmodule\n")
        self.assertEqual(partial["status"], "partial")
        self.assertEqual({i["path"] for i in partial["items"]}, {"top", "top.u"})
        self.assertEqual([(u["kind"], u["name"]) for u in partial["unresolved"]], [("package", "nopkg")])
        self.assertEqual(partial["errorCount"], 1)
        self.assertTrue(partial["diagnostics"])
        self.assertTrue(partial["partial"])
        two = run("module top; import p1::*; import p2::*; endmodule\n")
        self.assertEqual((two["status"], two["errorCount"]), ("partial", 2))
        self.assertEqual({u["name"] for u in two["unresolved"]}, {"p1", "p2"})
        for text in ("module top; import nopkg::*; missing_mod u(); endmodule\n",
                     "module leaf; endmodule\nmodule top; import nopkg::*; leaf u(); wire w = 1'b0 +; endmodule\n"):
            with self.subTest(text=text):
                failed = run(text)
                self.assertEqual(failed["status"], "error")
                self.assertEqual(failed["items"], [])

    def test_partial_marker_survives_a_node_limit(self):
        text = "module leaf; endmodule\nmodule top; import nopkg::*; leaf a(); leaf b(); leaf c(); endmodule\n"
        with TemporaryDirectory() as tmp:
            model = _model(Path(tmp), {"rtl/top.sv": text}, self.PROFILE)
            data = elaboration.payload(model)
            with unittest.mock.patch.object(elaboration, "MAX_NODES", 2):
                result = elaboration.compile_profile(data)
        self.assertEqual(result["status"], "limit")
        self.assertTrue(result["truncated"] and result["partial"])
        self.assertEqual([u["name"] for u in result["unresolved"]], ["nopkg"])

    def test_clean_design_has_no_unresolved_list(self):
        with TemporaryDirectory() as tmp:
            model = _model(Path(tmp), {"rtl/top.sv": "module top; endmodule\n"}, self.PROFILE)
            result = elaboration.compile_profile(elaboration.payload(model))
        self.assertEqual(result["status"], "elaborated")
        self.assertNotIn("unresolved", result)


if __name__ == "__main__":
    unittest.main()
