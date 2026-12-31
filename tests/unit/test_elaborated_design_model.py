from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import elaboration_adapter as ea

PROFILE = dict(id="P1", topModules=["top"], compilationUnits=[dict(id="U1", sources=["a.sv", "b.sv"])],
               orderedSources=["a.sv", "b.sv"], includeDirs=["inc"], defines=[["A", "1"], ["B", "2"]],
               parameterOverrides={"W": 8}, libraryMappings=[dict(library="work", path="lib/x.sv")],
               languageMode="systemverilog-2017", toolMode="pyslang", allowedEnvironment=["HOME"],
               args=["--top", "top"], toolExecutable="pyslang", toolVersion="1.0", libraryAllowlist=["lib/x.sv"])
SNAP = {"a.sv": b"module top; endmodule", "b.sv": b"module b; endmodule", "lib/x.sv": b"//"}


def digest(**edits):
    p = deepcopy(PROFILE)
    p.update(edits)
    return ea.input_digest(ea.normalize_profile(p), SNAP)


class ProfileTests(unittest.TestCase):
    def test_units_cannot_duplicate_or_reorder_sources(self):
        for units in ([dict(id='U1', sources=['a.sv', 'b.sv']), dict(id='U2', sources=['a.sv'])],
                      [dict(id='U1', sources=['b.sv', 'a.sv'])]):
            with self.assertRaises(ea.ProfileError):
                ea.normalize_profile(dict(PROFILE, compilationUnits=units))

    def test_fixed_fields_and_order_are_kept(self):
        p = ea.normalize_profile(PROFILE)
        self.assertEqual(p["defines"], [["A", "1"], ["B", "2"]])
        self.assertEqual(p["orderedSources"], ["a.sv", "b.sv"])
        self.assertEqual(p["compilationUnits"][0]["sources"], ["a.sv", "b.sv"])

    def test_missing_unknown_and_invalid_fields_are_rejected(self):
        for edit in (lambda p: p.pop("toolMode"), lambda p: p.update(extra=1), lambda p: p.update(languageMode="vhdl"),
                     lambda p: p.update(toolMode="vcs"), lambda p: p.update(topModules=[]),
                     lambda p: p.update(compilationUnits=[dict(id="U", sources=["zzz.sv"])]),
                     lambda p: p.update(orderedSources=["a.sv", "a.sv"]), lambda p: p.update(defines=[["A", "1"], ["A", "2"]])):
            p = deepcopy(PROFILE)
            edit(p)
            with self.assertRaises(ea.ProfileError):
                ea.normalize_profile(p)

    def test_project_profile_vocabulary_is_accepted(self):
        p = deepcopy(PROFILE)
        p.update(languageMode="systemverilog", toolMode="generic")
        normalized = ea.normalize_profile(p)
        self.assertEqual((normalized["languageMode"], normalized["toolMode"]), ("systemverilog", "generic"))

    def test_shell_expansion_and_unsafe_paths_are_rejected(self):
        for edit in (lambda p: p.update(orderedSources=["$HOME/a.sv"]), lambda p: p.update(args=["$(id)"]),
                     lambda p: p.update(defines=[["A", "`x`"]]), lambda p: p.update(includeDirs=["../x"]),
                     lambda p: p.update(includeDirs=["C:/x"]), lambda p: p.update(orderedSources=["*.sv"])):
            p = deepcopy(PROFILE)
            edit(p)
            with self.assertRaises(ea.ProfileError):
                ea.normalize_profile(p)


class DigestTests(unittest.TestCase):
    def test_staged_include_changes_digest_even_when_not_a_source(self):
        p = ea.normalize_profile(PROFILE)
        before = dict(SNAP, **{"inc/types.svh": b"typedef int t;"})
        after = dict(before, **{"inc/types.svh": b"typedef bit t;"})
        self.assertNotEqual(ea.input_digest(p, before), ea.input_digest(p, after))
        with self.assertRaises(ea.ProfileError):
            ea.input_digest(p, dict(SNAP, **{"../outside": b"bad"}))

    def test_same_input_same_digest(self):
        self.assertEqual(digest(), digest())

    def test_each_listed_input_changes_the_digest(self):
        base = digest()
        for edits in (dict(toolVersion="2.0"), dict(toolExecutable="other"), dict(args=["--top", "x"]),
                      dict(libraryAllowlist=[]), dict(defines=[["B", "2"], ["A", "1"]]), dict(includeDirs=["inc", "i2"]),
                      dict(compilationUnits=[dict(id="U1", sources=["a.sv"]), dict(id="U2", sources=["b.sv"])]),
                      dict(orderedSources=["b.sv", "a.sv"], compilationUnits=[dict(id="U1", sources=["b.sv", "a.sv"])])):
            self.assertNotEqual(digest(**edits), base, edits)

    def test_any_referenced_file_change_or_absence_is_visible(self):
        p = ea.normalize_profile(PROFILE)
        base = ea.input_digest(p, SNAP)
        for name in ("a.sv", "lib/x.sv"):
            self.assertNotEqual(ea.input_digest(p, dict(SNAP, **{name: b"changed"})), base)
        with self.assertRaises(ea.ProfileError):
            ea.input_digest(p, {k: v for k, v in SNAP.items() if k != "lib/x.sv"})

    def test_tool_identity_is_required(self):
        with self.assertRaises(ea.ProfileError):
            digest(toolVersion=None)


class AdapterTests(unittest.TestCase):
    def test_probe_reports_levels_and_unsupported(self):
        caps = ea.Adapter("pyslang", "1.0", runner=lambda *a: {}).probe()
        self.assertEqual(caps["levels"], ["L1"])
        self.assertEqual(caps["unsupported"], ["L2", "L3"])

    def test_without_runner_nothing_is_claimed(self):
        r = ea.Adapter("pyslang", "1.0").elaborate(PROFILE, SNAP)
        self.assertEqual(r["quality"], "unknown")
        self.assertEqual(r["unsupported"], ["L1", "L2", "L3"])

    def test_results_carry_all_fields_and_l1_does_not_imply_l3(self):
        ad = ea.Adapter("pyslang", "1.0", runner=lambda stage, p, s: dict(quality="L1", coveredFiles=["a.sv"]))
        for r in (ad.parse(PROFILE, SNAP), ad.elaborate(PROFILE, SNAP)):
            self.assertTrue(set(ea.RESULT_FIELDS) <= set(r))
            self.assertEqual(r["quality"], "L1")
            self.assertEqual(r["unsupported"], ["L2", "L3"])
            self.assertEqual(r["toolVersion"], "1.0")
            self.assertEqual(r["profileId"], "P1")

    def test_overclaimed_quality_is_downgraded_to_unknown(self):
        ad = ea.Adapter("pyslang", "1.0", runner=lambda *a: dict(quality="L3"))
        self.assertEqual(ad.elaborate(PROFILE, SNAP)["quality"], "unknown")
        ad = ea.Adapter("pyslang", "1.0", levels=("L1", "L3"), runner=lambda *a: dict(quality="L3"))
        self.assertEqual(ad.parse(PROFILE, SNAP)["quality"], "unknown")
        self.assertEqual(ad.elaborate(PROFILE, SNAP)["quality"], "L3")

    def test_make_result_rejects_bad_stage_and_quality(self):
        with self.assertRaises(ValueError):
            ea.make_result("lint", "L1", [], [], [], "d", "v")
        with self.assertRaises(ValueError):
            ea.make_result("parse", "L3", [], [], [], "d", "v")


class MacroScopeTests(unittest.TestCase):
    UNITS = [dict(id="U1", sources=["a.sv"], defines=[["X", "1"], ["Y", "2"]], includeDirs=["i1", "i2"]),
             dict(id="U2", sources=["b.sv"], defines=[["X", "9"]])]

    def test_unit_macro_scope_and_order_are_kept(self):
        p = ea.normalize_profile(dict(deepcopy(PROFILE), compilationUnits=self.UNITS))
        self.assertEqual(p["compilationUnits"][0]["defines"], [["X", "1"], ["Y", "2"]])
        self.assertEqual(p["compilationUnits"][0]["includeDirs"], ["i1", "i2"])
        self.assertEqual(p["compilationUnits"][1]["defines"], [["X", "9"]])
        self.assertEqual(p["compilationUnits"][1]["includeDirs"], [])

    def test_unit_macro_scope_changes_digest(self):
        base = digest(compilationUnits=self.UNITS)
        swapped = deepcopy(self.UNITS)
        swapped[0]["defines"].reverse()
        self.assertNotEqual(digest(compilationUnits=swapped), base)
        swapped = deepcopy(self.UNITS)
        swapped[0]["includeDirs"].reverse()
        self.assertNotEqual(digest(compilationUnits=swapped), base)
        swapped = deepcopy(self.UNITS)
        swapped[1]["defines"] = [["X", "8"]]
        self.assertNotEqual(digest(compilationUnits=swapped), base)

    def test_bad_unit_macro_scope_is_rejected(self):
        for bad in (dict(id="U", sources=["a.sv"], defines=[["X", "1"], ["X", "2"]]),
                    dict(id="U", sources=["a.sv"], includeDirs=["../x"]),
                    dict(id="U", sources=["a.sv"], defines=[["X", "$(id)"]]),
                    dict(id="U", sources=["a.sv"], other=1)):
            with self.assertRaises(ea.ProfileError):
                ea.normalize_profile(dict(deepcopy(PROFILE), compilationUnits=[bad]))


class PyslangRunnerTests(unittest.TestCase):
    def setUp(self):
        try:
            import pyslang
        except ImportError:
            self.skipTest("pyslang is not installed")
        self.adapter = ea.Adapter("pyslang", pyslang.__version__, runner=ea.pyslang_runner)

    def profile(self, **edits):
        return dict(deepcopy(PROFILE), **edits)

    def test_declared_parser_version_must_match_installed_pyslang(self):
        stale = ea.Adapter("pyslang", "1.0", runner=ea.pyslang_runner)
        result = stale.parse(PROFILE, SNAP)
        self.assertEqual(result["quality"], "unknown")
        self.assertIn("parser-version-mismatch", [d.get("code") for d in result["diagnostics"]])

    def test_uninterpreted_profile_items_are_reported(self):
        result = self.adapter.parse(self.profile(), SNAP)
        self.assertEqual(result["quality"], "L1")
        items = {d["item"] for d in result["diagnostics"] if d.get("code") == "profile-item-not-interpreted"}
        self.assertEqual(items, {"topModules", "parameterOverrides", "libraryMappings", "languageMode", "toolMode",
                                 "libraryAllowlist"})

    def test_header_change_changes_result_digest(self):
        snap = dict(SNAP, **{"a.sv": b'`include "h.svh"\nmodule top; endmodule', "inc/h.svh": b"`define H 1\n"})
        changed = dict(snap, **{"inc/h.svh": b"`define H 2\n"})
        before, after = self.adapter.parse(self.profile(), snap), self.adapter.parse(self.profile(), changed)
        self.assertNotEqual(before["inputDigest"], after["inputDigest"])

    def test_real_l1_parse_and_elaborate_cover_files_without_l3(self):
        for result in (self.adapter.parse(PROFILE, SNAP), self.adapter.elaborate(PROFILE, SNAP)):
            self.assertEqual(result["quality"], "L1")
            self.assertEqual(result["coveredFiles"], ["a.sv", "b.sv"])
            self.assertEqual(result["coveredScopes"], ["U1"])
            self.assertEqual(result["unsupported"], ["L2", "L3"])

    def test_syntax_error_gives_unknown_with_diagnostics(self):
        snap = dict(SNAP, **{"a.sv": b"module top( ;; endmodule extra garbage ("})
        result = self.adapter.parse(PROFILE, snap)
        self.assertEqual(result["quality"], "unknown")
        self.assertEqual(result["coveredFiles"], [])
        self.assertTrue(result["diagnostics"])

    def test_defines_and_include_dirs_reach_the_parser(self):
        snap = dict(SNAP, **{"a.sv": b'`include "h.svh"\nmodule top; `ifdef NOPE\n bad bad (\n`endif endmodule',
                             "inc/h.svh": b"`define H 1\n"})
        self.assertEqual(self.adapter.parse(self.profile(), snap)["quality"], "L1")
        self.assertEqual(self.adapter.parse(self.profile(includeDirs=["nowhere"]), snap)["quality"], "unknown")
        snap["a.sv"] = b"module top; `ifdef A\n bad bad (\n`endif endmodule"
        self.assertEqual(self.adapter.parse(self.profile(defines=[["A", "1"]]), snap)["quality"], "unknown")
        self.assertEqual(self.adapter.parse(self.profile(defines=[["B", "1"]]), snap)["quality"], "L1")

    def test_unit_macro_scope_is_not_guessed(self):
        units = [dict(id="U1", sources=["a.sv", "b.sv"], defines=[["X", "1"]])]
        result = self.adapter.parse(self.profile(compilationUnits=units), SNAP)
        self.assertEqual(result["quality"], "unknown")

    def test_partial_success_names_only_the_clean_units(self):
        units = [dict(id="U1", sources=["a.sv"]), dict(id="U2", sources=["b.sv"])]
        snap = dict(SNAP, **{"b.sv": b"module b( ;; endmodule extra garbage ("})
        result = self.adapter.parse(self.profile(compilationUnits=units), snap)
        self.assertEqual(result["quality"], "unknown")
        self.assertEqual(result["coveredFiles"], ["a.sv"])
        self.assertEqual(result["coveredScopes"], ["U1"])
        self.assertTrue(any(d.get("unit") == "U2" for d in result["diagnostics"]))


class CandidateLoaderTests(unittest.TestCase):
    def setUp(self):
        import model_loader
        self.load = model_loader.load_elaborated_candidate
        ad = ea.Adapter("pyslang", "1.0", runner=lambda *a: dict(quality="L1", coveredFiles=["a.sv"]))
        self.good = ad.elaborate(PROFILE, SNAP)

    def test_adapter_result_is_accepted(self):
        accepted, problems = self.load(self.good)
        self.assertEqual(problems, [])
        self.assertIs(accepted, self.good)

    def test_unknown_result_is_accepted(self):
        r = ea.Adapter("pyslang", "1.0").parse(PROFILE, SNAP)
        self.assertEqual(self.load(r)[1], [])

    def test_schema_violations_are_rejected(self):
        for edit in (lambda r: r.pop("inputDigest"), lambda r: r.update(extra=1), lambda r: r.update(quality="L9"),
                     lambda r: r.update(inputDigest="xyz"), lambda r: r.update(stage="lint")):
            r = deepcopy(self.good)
            edit(r)
            self.assertEqual(self.load(r)[0], None)
        self.assertEqual(self.load([])[1][0]["code"], "not_object")

    def test_overclaims_are_rejected(self):
        for edit, code in ((lambda r: r.update(stage="parse", quality="L3", unsupported=[]), "parse_overclaim"),
                           (lambda r: r.update(quality="L3", unsupported=["L3"]), "quality_listed_unsupported"),
                           (lambda r: r.update(unsupported=[]), "unsupported_not_declared"),
                           (lambda r: r.update(coveredFiles=[]), "quality_without_coverage")):
            r = deepcopy(self.good)
            edit(r)
            accepted, problems = self.load(r)
            self.assertIsNone(accepted)
            self.assertIn(code, [p["code"] for p in problems])


if __name__ == "__main__":
    unittest.main()
