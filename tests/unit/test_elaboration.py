from pathlib import Path
import sys
import unittest
import unittest.mock
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import elaboration
from source_index import open_source


class ElaborationTests(unittest.TestCase):
    def test_include_scan_ignores_comments_strings_and_escaped_names(self):
        text = ('// `include "missing1.svh"\n'
                '/* `include "missing2.svh"\n */\n'
                'string s = "\\\"`include missing3";\n'
                '\\escaped`include  \n'
                '`include "real.svh" // registered\r\n')
        self.assertEqual(list(elaboration.literal_includes(text)), ['real.svh'])
        for directive in ('`include `HEADER\n', '`include "../outside.svh"\n',
                          '`include "/outside.svh"\n'):
            with self.assertRaises(ValueError):
                list(elaboration.literal_includes(directive))

    def test_repeated_includes_are_resolved_once_and_keep_source_order(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "rtl").mkdir()
            texts = {"rtl/top.sv": '`include "leaf.svh"\n' * 100,
                     "rtl/leaf.svh": "// leaf\n"}
            for path, text in texts.items():
                (root / path).write_text(text, encoding="utf8")
            records = {path: dict(kind="Artifact", path=path, profiles=["default"]) for path in texts}
            profile = dict(orderedSources=list(texts), includeDirs=[], topModules=["top"],
                           defines={}, parameterOverrides={})
            model = SimpleNamespace(root=root, profile="default", records=records, profiles={"default": profile},
                sources={path: open_source(root / path) for path in texts})
            import model_loader
            with unittest.mock.patch.object(model_loader, "safe_path", wraps=model_loader.safe_path) as safe:
                result = elaboration.payload(model)
            self.assertEqual(safe.call_count, 1)
            self.assertEqual([item["path"] for item in result["sources"]], list(texts))
            self.assertEqual(result["includes"], [])
            self.assertEqual(result["includeEdges"], {"rtl/top.sv": ["rtl/leaf.svh"]})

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

    def test_same_module_under_two_profiles_keeps_each_profile_width(self):
        # AT-029 profile axis: one module definition, two profiles that choose different parameter values.
        text = ("module leaf #(parameter int WIDTH=8)(input logic [WIDTH-1:0] a, output logic [WIDTH-1:0] y); assign y=a; endmodule\n"
                "module top #(parameter int W=8)(); leaf #(.WIDTH(W)) u(); endmodule\n")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "rtl").mkdir()
            (root / "rtl/v.sv").write_text(text, encoding="utf-8")
            records = {"ART-V": dict(kind="Artifact", path="rtl/v.sv", profiles=["p8", "p16"])}
            profiles = {name: dict(orderedSources=["rtl/v.sv"], includeDirs=[], topModules=["top"], defines={},
                                   parameterOverrides={"W": width})
                        for name, width in (("p8", "8"), ("p16", "16"))}
            sources = {"ART-V": open_source(root / "rtl/v.sv")}
            results = {}
            for name in profiles:
                model = SimpleNamespace(root=root, profile=name, records=records, profiles=profiles, sources=sources)
                results[name] = elaboration.compile_profile(elaboration.payload(model))
            for name, width in (("p8", 8), ("p16", 16)):
                result = results[name]
                self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
                items = {row["path"]: row for row in result["items"]}
                self.assertEqual(items["top.u"]["module"], "leaf")
                self.assertEqual(items["top.u"]["parameters"], {"WIDTH": str(width)})
                ports = {p["name"]: p["type"] for p in items["top.u"]["ports"]}
                self.assertEqual(ports, {"a": f"logic[{width - 1}:0]", "y": f"logic[{width - 1}:0]"})

    def test_profile_without_artifact_membership_does_not_see_the_module(self):
        # Negative case: a profile that does not list the artifact must not elaborate the module from another profile.
        text = "module leaf #(parameter int WIDTH=8)(input logic [WIDTH-1:0] a); endmodule\nmodule top(); leaf u(.a('0)); endmodule\n"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "rtl").mkdir()
            (root / "rtl/v.sv").write_text(text, encoding="utf-8")
            (root / "rtl/other.sv").write_text("module top(); endmodule\n", encoding="utf-8")
            records = {"ART-V": dict(kind="Artifact", path="rtl/v.sv", profiles=["p8"]),
                       "ART-O": dict(kind="Artifact", path="rtl/other.sv", profiles=["other"])}
            profiles = {"p8": dict(orderedSources=["rtl/v.sv"], includeDirs=[], topModules=["top"], defines={},
                                   parameterOverrides={}),
                        "other": dict(orderedSources=["rtl/other.sv"], includeDirs=[], topModules=["top"],
                                      defines={}, parameterOverrides={})}
            sources = {"ART-V": open_source(root / "rtl/v.sv"), "ART-O": open_source(root / "rtl/other.sv")}
            model = SimpleNamespace(root=root, profile="other", records=records, profiles=profiles, sources=sources)
            result = elaboration.compile_profile(elaboration.payload(model))
            self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
            self.assertEqual({row["path"] for row in result["items"]}, {"top"})

    def test_parameter_variants_keep_instances_apart_and_never_fake_a_width(self):
        # #172 acceptance probes: every way of choosing the width, an unresolved width, and equal widths.
        leaf = "module leaf #(parameter int WIDTH=8)(input logic [WIDTH-1:0] a, output logic [WIDTH-1:0] y); assign y=a; endmodule\n"
        def run(top_body, extra=""):
            result = self._elaborate_fixture(relative="rtl/v.sv", text=leaf + extra + "module top;\n" + top_body + "endmodule\n")
            return result, {row["path"]: row for row in result["items"]}
        widths = lambda items, *paths: [items[p]["parameters"]["WIDTH"] for p in paths]
        positional, items = run("logic [15:0] x; leaf #(8) u8(.a(8'd0)); leaf #(16) u16(.a(16'd0));\n")
        self.assertEqual(positional["status"], "elaborated", positional.get("diagnostics"))
        self.assertEqual(widths(items, "top.u8", "top.u16"), ["8", "16"])
        derived, items = run("localparam int W = 4*4; leaf #(.WIDTH(W)) u16(.a(16'd0)); leaf #(.WIDTH(W/2)) u8(.a(8'd0));\n")
        self.assertEqual(widths(items, "top.u16", "top.u8"), ["16", "8"])
        looped, items = run("for (genvar i = 0; i < 2; i++) begin : g leaf #(.WIDTH(8*(i+1))) u(.a('0)); end\n")
        self.assertEqual(widths(items, "top.g[0].u", "top.g[1].u"), ["8", "16"])
        same, items = run("leaf #(8) x(.a(8'd0)); leaf #(8) y(.a(8'd0));\n")
        self.assertEqual(set(items) - {"top"}, {"top.x", "top.y"})            # equal widths are still two instances
        unresolved, items = run("leaf #(.WIDTH(nopkg::W)) u(.a('0));\n")
        # A pkg::CONST used as a parameter value is an unresolved package (ELAB-D06): partial, the width stays unset.
        self.assertEqual(unresolved["status"], "partial")
        self.assertEqual([(u["kind"], u["name"]) for u in unresolved["unresolved"]], [("package", "nopkg")])
        self.assertEqual(items["top.u"]["parameters"]["WIDTH"], "<unset>", "an unresolved width must not be a fabricated value")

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
        result = elaboration.compile_profile(dict(sources=[dict(id="ART-RTL", path="top.sv", text=source)],
            includes=[], includeDirs=[], tops=["top"], defines={"BASE": "2"}, parameters={"N": "3"}))
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        leaves = [row for row in result["items"] if row["module"] == "leaf"]
        self.assertEqual([row["path"] for row in leaves], ["top.g[0].u", "top.g[1].u", "top.g[2].u"])
        self.assertEqual([row["parameters"]["W"] for row in leaves], ["2", "3", "4"])
        self.assertEqual(leaves[2]["artifactId"], "ART-RTL")

    def test_invalid_design_is_not_reported_as_elaborated(self):
        result = elaboration.compile_profile(dict(sources=[dict(id="ART-RTL", path="top.sv", text="module top; missing u(); endmodule")],
            includes=[], includeDirs=[], tops=["top"], defines={}, parameters={}))
        self.assertEqual(result["status"], "error")
        self.assertFalse(result["items"])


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
                            ("top", self.digest(base, topModules=["other"])),
                            ("language mode", self.digest(base, languageMode="verilog")),
                            ("tool mode", self.digest(base, toolMode="lint"))):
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

    def test_unresolved_typedef_gives_a_partial_hierarchy(self):
        def run(text):
            with TemporaryDirectory() as tmp:
                model = _model(Path(tmp), {"rtl/top.sv": text}, self.PROFILE)
                return elaboration.compile_profile(elaboration.payload(model))
        result = run("module leaf; endmodule\nmodule top; mytype_t x; leaf u(); endmodule\n")
        self.assertEqual((result["status"], result["partial"]), ("partial", True))
        self.assertEqual({i["path"] for i in result["items"]}, {"top", "top.u"})
        self.assertEqual([(u["kind"], u["name"]) for u in result["unresolved"]], [("typedef", "mytype_t")])
        two = run("module top; mytype_t x; other_t y; endmodule\n")
        self.assertEqual((two["status"], two["errorCount"]), ("partial", 2))
        self.assertEqual({u["name"] for u in two["unresolved"]}, {"mytype_t", "other_t"})

    def test_undeclared_identifier_outside_a_type_position_stays_an_error(self):
        def run(text):
            with TemporaryDirectory() as tmp:
                model = _model(Path(tmp), {"rtl/top.sv": text}, self.PROFILE)
                return elaboration.compile_profile(elaboration.payload(model))
        for text in ("module top; wire y = zz; endmodule\n",
                     "module top; mytype_t x; missing_mod u(); endmodule\n",
                     "module top; mytype_t x; wire y = zz; endmodule\n"):
            with self.subTest(text=text):
                failed = run(text)
                self.assertEqual(failed["status"], "error")
                self.assertEqual(failed["items"], [])
        self.assertEqual(run("module top; wire y = zz; endmodule\n")["unresolved"][0]["kind"], "identifier")

    def test_clean_design_has_no_unresolved_list(self):
        with TemporaryDirectory() as tmp:
            model = _model(Path(tmp), {"rtl/top.sv": "module top; endmodule\n"}, self.PROFILE)
            result = elaboration.compile_profile(elaboration.payload(model))
        self.assertEqual(result["status"], "elaborated")
        self.assertNotIn("unresolved", result)


class ProfileSeparationTests(unittest.TestCase):
    @staticmethod
    def _multi(root, files, profiles):
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, encoding="utf-8")
        records = {"ART-" + str(i): dict(kind="Artifact", path=path, profiles=[name for name, p in profiles.items()
                   if path in p["orderedSources"]]) for i, path in enumerate(files)}
        sources = {aid: open_source(root / r["path"]) for aid, r in records.items()}
        return SimpleNamespace(root=root, profile=None, records=records, profiles=profiles, sources=sources)

    @staticmethod
    def _run(model, name):
        model.profile = name
        return elaboration.compile_profile(elaboration.payload(model))

    def test_same_module_under_two_profiles_keeps_each_width(self):
        # AT-029: one source text, one module definition; each profile's parameter choice stays on its own instances.
        text = ("module leaf #(parameter int WIDTH=8)(input logic [WIDTH-1:0] a); endmodule\n"
                "module top #(parameter int W=8)(input logic [W-1:0] a);\n"
                " leaf #(.WIDTH(W)) u(.a(a));\nendmodule\n")
        base = dict(orderedSources=["rtl/v.sv"], includeDirs=[], topModules=["top"], defines={})
        profiles = {"p8": dict(base, parameterOverrides={"W": "8"}),
                    "p16": dict(base, parameterOverrides={"W": "16"})}
        with TemporaryDirectory() as tmp:
            model = self._multi(Path(tmp), {"rtl/v.sv": text}, profiles)
            for name, width in (("p8", 8), ("p16", 16)):
                with self.subTest(profile=name):
                    result = self._run(model, name)
                    self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
                    items = {row["path"]: row for row in result["items"]}
                    self.assertEqual(items["top.u"]["module"], "leaf")
                    self.assertEqual(items["top.u"]["parameters"], {"WIDTH": str(width)})
                    self.assertEqual(items["top"]["parameters"], {"W": str(width)})
                    self.assertEqual({p["name"]: p["type"] for p in items["top.u"]["ports"]},
                                     {"a": f"logic[{width - 1}:0]"})

    def test_same_module_name_in_another_profile_is_not_linked(self):
        # FX-09: a module with the same name in another profile's artifact is never used by this profile.
        profiles = {"pA": dict(orderedSources=["rtl/a.sv"], includeDirs=[], topModules=["top"], defines={},
                               parameterOverrides={}),
                    "pB": dict(orderedSources=["rtl/b.sv"], includeDirs=[], topModules=["top"], defines={},
                               parameterOverrides={})}
        files = {"rtl/a.sv": "module leaf #(parameter int WIDTH=8)(input logic [WIDTH-1:0] a); endmodule\n"
                             "module top; leaf u(.a('0)); endmodule\n",
                 "rtl/b.sv": "module leaf #(parameter int WIDTH=16)(input logic [WIDTH-1:0] a); endmodule\n"
                             "module top; leaf u(.a('0)); endmodule\n"}
        with TemporaryDirectory() as tmp:
            model = self._multi(Path(tmp), files, profiles)
            a = self._run(model, "pA")
            b = self._run(model, "pB")
            self.assertEqual(a["status"], "elaborated", a.get("diagnostics"))
            self.assertEqual(b["status"], "elaborated", b.get("diagnostics"))
            self.assertEqual({row["artifactId"] for row in a["items"]}, {"ART-0"})
            self.assertEqual({row["artifactId"] for row in b["items"]}, {"ART-1"})
            self.assertEqual({row["parameters"]["WIDTH"] for row in a["items"] if row["module"] == "leaf"}, {"8"})
            self.assertEqual({row["parameters"]["WIDTH"] for row in b["items"] if row["module"] == "leaf"}, {"16"})
            model.profile = "pA"
            foreign = dict(profiles["pA"], orderedSources=["rtl/b.sv"])
            model.profiles = dict(profiles, pA=foreign)
            with self.assertRaises(ValueError):
                elaboration.payload(model)

    def test_stored_result_names_each_mutated_part(self):
        # FX-10: a changed, removed or never-run configuration is reported as such, not as current.
        base = dict(orderedSources=["rtl/top.sv"], includeDirs=[], topModules=["top"], defines={}, parameterOverrides={})
        text = "module top #(parameter W=1); endmodule\n"
        def data_for(source, **changes):
            with TemporaryDirectory() as tmp:
                model = _model(Path(tmp), {"rtl/top.sv": source}, dict(base, **changes))
                return elaboration.payload(model)
        stored_data = data_for(text)
        stored = dict(configDigest=elaboration.config_digest(stored_data), configParts=elaboration.config_parts(stored_data))
        self.assertEqual(elaboration.invalidated_by(stored, data_for(text)), [])
        self.assertEqual(elaboration.invalidated_by(stored, data_for(text + "// x\n")), ["sources"])
        self.assertEqual(elaboration.invalidated_by(stored, data_for(text, parameterOverrides={"W": "2"})), ["parameters"])
        self.assertEqual(elaboration.invalidated_by(None, data_for(text)), ["unknown"])
        self.assertEqual(elaboration.invalidated_by({"configDigest": "x"}, data_for(text)), ["unknown"])


if __name__ == "__main__":
    unittest.main()
