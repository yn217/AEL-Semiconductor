"""#364: independent provisional docs/49 acceptance oracles.

These are synthetic observations, not product execution evidence. A missing
navigation capability is a failing acceptance test.
"""
import unittest

from sael.core import dft_contract as d


class Dft364Acceptance(unittest.TestCase):
    def test_49_at_01_normal_and_boundary(self):
        # Both disabled is a boundary state, and both enabled violates exclusion.
        for functional, test, expected in (
            (True, False, "ok"), (False, True, "ok"),
            (False, False, "ok"), (True, True, "violation"),
        ):
            with self.subTest(functional=functional, test=test):
                modes = [dict(id="F", kind="functional", active=functional),
                         dict(id="T", kind="test", active=test)]
                self.assertEqual(d.check_mode_exclusion(modes)["status"], expected)

    def test_49_at_02_fault_and_evidence(self):
        base = dict(profile="P", snapshot="S", modes=[], chains=[], memoryTests=[])
        for memories, expected in (
            ([], []),
            ([dict(id="M", anchorRef="SPEC-M")], [dict(code="MEMORY_UNASSIGNED", id="M", anchorRef="SPEC-M")]),
        ):
            self.assertEqual(d.build_view(dict(base, memories=memories), None, "P", "S")["memories"]["findings"], expected)

    def test_49_at_03_undefined_unknown_not_applicable(self):
        events = dict(start="s", done="d", fail="f", repair="r", recovery_init="i")
        self.assertEqual(d.check_memory_test_expectations(events, "repair")["events"]["repair"], "ok")
        missing = dict(events, repair=None)
        self.assertEqual(d.check_memory_test_expectations(missing)["events"]["repair"], "unknown")
        self.assertEqual(d.check_memory_test_expectations(missing, "none")["events"]["repair"], "not_applicable")

    def test_49_at_04_source_and_rtl_pattern_navigation_targets(self):
        # Explicit fixture references must survive the Core view before the
        # common Viewer can navigate in either direction.
        contract = dict(profile="P", snapshot="S", modes=[], chains=[],
                        memories=[dict(id="M", anchorRef="SPEC-M")],
                        memoryTests=[dict(id="T", memoryRef="M", algorithmRef="A",
                                          startEvent="s", doneEvent="d", resultRule="r",
                                          rtlAnchorRef="RTL-M", patternAnchorRef="PAT-M")])
        row = d.build_view(contract, None, "P", "S")["memories"]["rows"][0]
        self.assertEqual(row.get("anchorRef"), "SPEC-M")
        self.assertEqual((row.get("rtlAnchorRef"), row.get("patternAnchorRef")), ("RTL-M", "PAT-M"),
                         "RTL/pattern navigation targets are not exposed by the DFT view")

    def test_49_at_04_multiple_assignments_keep_distinct_targets(self):
        contract = dict(profile="P", snapshot="S", modes=[], chains=[],
                        memories=[dict(id="M")],
                        memoryTests=[dict(id="T1", memoryRef="M", rtlAnchorRef="RTL-1", patternAnchorRef="PAT"),
                                     dict(id="T2", memoryRef="M", rtlAnchorRef="RTL-2", patternAnchorRef="PAT")])
        row = d.build_view(contract, None, "P", "S")["memories"]["rows"][0]
        self.assertEqual(row["rtlAnchorRefs"], ["RTL-1", "RTL-2"])
        self.assertNotIn("rtlAnchorRef", row)
        self.assertEqual(row["patternAnchorRefs"], ["PAT"])

    def test_49_at_05_scope_changes(self):
        tests = [dict(id="T", memoryRef="M")]
        report = dict(results=[dict(testRef="T", result="pass", snapshot="S", profile="P")])
        self.assertEqual(d.external_report(tests, report, "P", "S")["rows"][0]["result"], "pass")
        for snapshot, profile in (("S2", "P"), ("S", "P2")):
            self.assertEqual(d.external_report(tests, report, profile, snapshot)["rows"][0]["result"], "stale")

    def test_dft_d01_assignment(self):
        assignments = [dict(memoryRef="M1", algorithmRef="A")]
        self.assertEqual(d.check_memory_assignment(["M1"], assignments)["status"], "ok")
        self.assertEqual(d.check_memory_assignment(["M1", "M2"], assignments)["findings"],
                         [dict(code="UNASSIGNED_MEMORY", memoryRef="M2")])

    def test_dft_d02_recovery(self):
        events = dict(start="s", done="d", fail="f", repair="r", recovery_init="i")
        self.assertEqual(d.check_memory_test_expectations(events, "repair")["status"], "ok")
        self.assertEqual(d.check_memory_test_expectations(dict(events, recovery_init=None), "repair")["unknowns"],
                         [dict(code="EXPECTATION_MISSING", event="recovery_init")])

    def test_dft_d03_scan(self):
        self.assertEqual((d.scan_phase(True), d.scan_phase(False, True)), ("shift", "capture"))
        self.assertEqual(d.check_scan_phases(dict(shift="x", capture="x"))["status"], "violation")

    def test_dft_d04_fail_and_not_run(self):
        self.assertEqual(d.memory_result(True, True, True), "fail")
        self.assertEqual(d.memory_result(False, None, None), "not_run")

    def test_dft_d05_atpg_configuration(self):
        self.assertEqual(d.check_atpg_config("C1", "C1"), "ok")
        self.assertEqual(d.check_atpg_config("C1", "C2"), "stale")
        self.assertEqual(d.check_atpg_config(None, "C2"), "unknown")


if __name__ == "__main__":
    unittest.main()
