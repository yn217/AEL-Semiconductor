from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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

    def test_shell_expansion_and_unsafe_paths_are_rejected(self):
        for edit in (lambda p: p.update(orderedSources=["$HOME/a.sv"]), lambda p: p.update(args=["$(id)"]),
                     lambda p: p.update(defines=[["A", "`x`"]]), lambda p: p.update(includeDirs=["../x"]),
                     lambda p: p.update(includeDirs=["C:/x"]), lambda p: p.update(orderedSources=["*.sv"])):
            p = deepcopy(PROFILE)
            edit(p)
            with self.assertRaises(ea.ProfileError):
                ea.normalize_profile(p)


class DigestTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
