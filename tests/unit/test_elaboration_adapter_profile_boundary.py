import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import elaboration_adapter as adapter


def profile():
    return dict(id="P", topModules=["top"], compilationUnits=[dict(id="U", sources=["a.sv", "b.sv"])],
                orderedSources=["a.sv", "b.sv"], includeDirs=[], defines=[], parameterOverrides=[],
                libraryMappings=[], languageMode="systemverilog", toolMode="generic", allowedEnvironment=[])


class AdapterProfileBoundaryTests(unittest.TestCase):
    def test_malformed_macro_pairs_raise_profile_error(self):
        for row in ([], ["X"], ["X", "1", "extra"], [3, "1"], ["X", {}], True):
            with self.subTest(row=row), self.assertRaises(adapter.ProfileError):
                adapter.normalize_profile(dict(profile(), defines=[row]))

    def test_compilation_units_require_unique_ids_and_complete_coverage(self):
        for units in (None, [dict(id="U", sources=["a.sv"])],
                      [dict(id="U", sources=["a.sv"]), dict(id="U", sources=["b.sv"])]):
            with self.subTest(units=units), self.assertRaises(adapter.ProfileError):
                adapter.normalize_profile(dict(profile(), compilationUnits=units))

    def test_tool_identity_must_be_literal_when_present(self):
        for value in (42, "", "$(command)"):
            with self.subTest(value=value), self.assertRaises(adapter.ProfileError):
                adapter.normalize_profile(dict(profile(), toolVersion=value))
