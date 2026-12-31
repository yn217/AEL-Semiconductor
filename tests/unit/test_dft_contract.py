"""#361 + #363: docs/49 §9.2/§9.4/§9.5 DFT-D01..D05 on small fixtures. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import dft_contract as d


class DftAnalysis(unittest.TestCase):
    def test_empty_clock_rules_and_missing_memory_refs_are_unknown(self):
        self.assertEqual(d.check_clock_reset_switch(dict(clockRefs=[], resetRules=[]),
                                                      dict(clockRefs=[], resetRules=[]))["status"], "unknown")
        result = d.check_memory_assignment(["mem", None], [dict(memoryRef=None)])
        self.assertEqual(result["status"], "unknown")
        self.assertFalse(result["findings"])

    def test_unknown_clock_markers_and_simultaneous_scan_capture(self):
        result = d.check_clock_reset_switch(dict(clockRefs={"status": "unknown"}, resetRules=[]),
                                            dict(clockRefs=["clk"], resetRules=[]))
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(d.scan_phase(True, True), "unknown")
        self.assertEqual(d.check_clock_reset_switch(dict(clockRefs="clk", resetRules="rst"),
                                                   dict(clockRefs=["clk"], resetRules=["rst"]))["switches"], [])

    def test_mode_exclusion(self):
        f = dict(id="F", kind="functional", active=True)
        self.assertEqual(d.check_mode_exclusion([f, dict(id="T", kind="test", active=False)])["status"], "ok")
        self.assertEqual(d.check_mode_exclusion([f, dict(id="T", kind="test", active=True)])["status"], "violation")
        self.assertEqual(d.check_mode_exclusion([f, dict(id="T", kind="test")])["status"], "unknown")
        self.assertEqual(d.check_mode_exclusion([f, dict(id="T", kind="bist", active=False)])["status"], "unknown")
        with self.assertRaises(ValueError):
            d.check_mode_exclusion([dict(id="T", kind="test", active=1)])

    def test_clock_reset_switch(self):
        func = dict(clockRefs=["clk"], resetRules=["rst_n"])
        self.assertEqual(d.check_clock_reset_switch(dict(clockRefs=["clk"], resetRules=["rst_n"]), func)["status"], "ok")
        r = d.check_clock_reset_switch(dict(clockRefs=["tck"], resetRules=["rst_n"]), func)
        self.assertEqual((r["status"], r["switches"][0]["code"]), ("ok", "CLOCK_SWITCH"))
        self.assertEqual(d.check_clock_reset_switch(dict(clockRefs=["tck"], resetRules=[]), func)["status"], "violation")
        self.assertEqual(d.check_clock_reset_switch(dict(clockRefs=["clk"]), func)["status"], "unknown")

    def test_d03_shift_capture(self):
        self.assertEqual(d.scan_phase(True), "shift")
        self.assertEqual(d.scan_phase(False, True), "capture")
        self.assertEqual(d.scan_phase(False, False), "idle")
        self.assertEqual(d.scan_phase(False), "unknown")
        self.assertEqual(d.scan_phase(None, True), "unknown")
        self.assertEqual(d.check_scan_phases(dict(shift="a", capture="b"))["status"], "ok")
        self.assertEqual(d.check_scan_phases(dict(shift="a", capture="a"))["status"], "violation")
        self.assertEqual(d.check_scan_phases(dict(shift="a"))["status"], "unknown")

    def test_d01_memory_assignment(self):
        ok = [dict(memoryRef="m0", algorithmRef="march"), dict(memoryRef="m1", algorithmRef="march")]
        self.assertEqual(d.check_memory_assignment(["m0", "m1"], ok)["status"], "ok")
        r = d.check_memory_assignment(["m0", "m1", "m2"], ok)
        self.assertEqual([f["code"] for f in r["findings"]], ["UNASSIGNED_MEMORY"])
        r = d.check_memory_assignment(["m0"], ok + [dict(memoryRef="m0", algorithmRef="x")])
        codes = [f["code"] for f in r["findings"]]
        self.assertIn("DUPLICATE_ASSIGNMENT", codes)
        self.assertIn("ASSIGNED_NOT_TARGET", codes)
        self.assertEqual(d.check_memory_assignment(["m0"], [dict(memoryRef="m0")])["findings"][0]["code"], "NO_ALGORITHM")
        self.assertEqual(d.check_memory_assignment(None, ok)["status"], "unknown")
        self.assertEqual(d.check_memory_assignment([], [])["status"], "ok")

    def test_d02_events_separate(self):
        full = dict(start="s", done="d", fail="f", repair="r", recovery_init="i")
        self.assertEqual(d.check_memory_test_expectations(full, "repair")["status"], "ok")
        r = d.check_memory_test_expectations(dict(full, recovery_init=None), "repair")
        self.assertEqual((r["status"], r["events"]["recovery_init"]), ("unknown", "unknown"))
        self.assertEqual(d.check_memory_test_expectations(dict(full, done="s"), "repair")["status"], "violation")
        norepair = dict(full, repair=None)
        self.assertEqual(d.check_memory_test_expectations(norepair, "none")["events"]["repair"], "not_applicable")
        self.assertEqual(d.check_memory_test_expectations(norepair)["status"], "unknown")

    def test_d04_fail_vs_not_run(self):
        self.assertEqual(d.memory_result(False, None, None), "not_run")
        self.assertEqual(d.memory_result(False, True, False), "unknown")
        self.assertEqual(d.memory_result(False, False, True), "unknown")
        self.assertEqual(d.memory_result(True, True, True), "fail")
        self.assertEqual(d.memory_result(True, True, False), "pass")
        self.assertEqual(d.memory_result(True, False, None), "incomplete")
        self.assertEqual(d.memory_result(None, None, None), "unknown")
        self.assertEqual(d.memory_result(True, True, None), "unknown")

    def test_coverage_separate_and_d05(self):
        r = d.keep_coverage_separate([dict(kind="atpg", value=98), dict(kind="functional", value=70)])
        self.assertEqual((len(r["groups"]["atpg"]), len(r["groups"]["functional"]), r["status"]), (1, 1, "ok"))
        self.assertNotIn("combined", r)
        self.assertEqual(d.keep_coverage_separate([dict(kind="line", value=1)])["status"], "unknown")
        self.assertEqual(d.check_atpg_config("v1", "v2"), "stale")
        self.assertEqual(d.check_atpg_config("v1", "v1"), "ok")
        self.assertEqual(d.check_atpg_config(None, "v1"), "unknown")

import dft_contract as dft


def A(n):
    return dict(anchorRef="ANC-" + n, span=dict(startLine=1, endLine=2))


MODES = [dict(id="M-FUNC", kind="functional", entryConditions="test_en==0", exitConditions="test_en==1",
              clockRefs=["clk"], resetRules="rst_n", scanEnableRule="scan_en==0", **A("F")),
         dict(id="M-TEST", kind="test", entryConditions="test_en==1", exitConditions="test_en==0",
              clockRefs=["tclk"], resetRules="rst_n", scanEnableRule="scan_en", exclusiveWith="M-FUNC", **A("T"))]
MEMS = [dict(id="MEM-A", **A("A")), dict(id="MEM-B", **A("B"))]
TESTS = [dict(id="T-A", memoryRef="MEM-A", algorithmRef="march", startEvent="s", doneEvent="d", resultRule="r", **A("TA"))]
CONTRACT = dict(profile="p1", snapshot="s1", modes=MODES, memories=MEMS, memoryTests=TESTS,
                chains=[dict(id="C1", modeRef="M-TEST", clockDomainRef="tclk", orderedElementRefs=["f1", "f2"],
                             phases=["shift", "capture"], **A("C1"))])


def codes(f):
    return [x["code"] for x in f]


class DftGui(unittest.TestCase):
    def test_duplicate_or_unpinned_report_cannot_pass(self):
        row = dict(testRef="T-A", result="pass", profile="p1", snapshot="s1")
        duplicate = dft.external_report(TESTS, dict(results=[row, row]), "p1", "s1")
        self.assertEqual(duplicate["rows"][0]["result"], "unknown")
        self.assertIn("REPORT_DUPLICATE_RESULT", codes(duplicate["findings"]))
        unpinned = dft.external_report(TESTS, dict(results=[dict(testRef="T-A", result="pass")]), None, None)
        self.assertEqual(unpinned["rows"][0]["result"], "unknown")

    def test_d01_unassigned_memory(self):
        r = dft.memory_assignment(MEMS, TESTS)
        self.assertEqual([x["status"] for x in r["rows"]], ["assigned", "unassigned"])
        self.assertIn("MEMORY_UNASSIGNED", codes(r["findings"]))

    def test_repair_policy_is_shown_and_missing_is_unknown(self):
        tests = [dict(TESTS[0], repairPolicy="repair on fail")]
        row = dft.memory_assignment(MEMS, tests)["rows"][0]
        self.assertEqual(row["repairPolicies"], ["repair on fail"])
        row = dft.memory_assignment(MEMS, TESTS)["rows"][0]
        self.assertEqual(row["repairPolicies"], ["unknown"])
        row = dft.memory_assignment(MEMS, [dict(TESTS[0], repairPolicy=dict(status="unknown"))])["rows"][0]
        self.assertEqual(row["repairPolicies"], ["unknown"])

    def test_out_of_scope_must_be_declared(self):
        r = dft.memory_assignment([dict(id="X", outOfScope=True, outOfScopeReason="not a target", sourceAnchorRefs=["A"])], [])
        self.assertEqual(r["rows"][0]["status"], "outOfScope")
        self.assertEqual(r["findings"], [])
        r = dft.memory_assignment([dict(id="X", outOfScope=True)], [])
        self.assertEqual(r["rows"][0]["status"], "unknown")
        self.assertEqual(r["findings"][0]["code"], "MEMORY_EXCLUSION_UNSUPPORTED")

    def test_d03_shift_capture_must_be_separate(self):
        bad = [dict(CONTRACT["chains"][0], phases=["shift"])]
        self.assertIn("CHAIN_PHASE_NOT_SEPARATED", codes(dft.chain_list(bad, MODES)["findings"]))
        self.assertEqual(dft.chain_list(CONTRACT["chains"], MODES)["findings"], [])

    def test_missing_fields_are_unknown_not_empty(self):
        r = dft.mode_table([dict(id="M", kind="test")])
        self.assertEqual(r["rows"][0]["entryConditions"], "unknown")
        self.assertIn("ENTRYCONDITIONS_UNKNOWN", codes(r["findings"]))
        c = dft.chain_list([dict(id="C", modeRef="M")], [dict(id="M")])
        self.assertEqual(c["rows"][0]["elementCount"], "unknown")

    def test_exclusivity_not_assumed(self):
        modes = [dict(m) for m in MODES]
        for m in modes:
            m.pop("exclusiveWith", None)
        self.assertIn("MODE_EXCLUSIVITY_UNKNOWN", codes(dft.mode_table(modes)["findings"]))
        self.assertEqual(dft.mode_table(MODES)["findings"], [])

    def test_entry_conflict_and_duplicates(self):
        modes = [dict(MODES[0]), dict(MODES[1], entryConditions=MODES[0]["entryConditions"], id="M-FUNC")]
        c = codes(dft.mode_table(modes)["findings"])
        self.assertIn("MODE_ENTRY_CONFLICT", c)
        self.assertIn("DUPLICATE_ID", c)

    def test_element_in_two_chains_and_missing_mode(self):
        chains = [dict(id="C1", modeRef="M-TEST", clockDomainRef="t", orderedElementRefs=["f"]),
                  dict(id="C2", modeRef="NOPE", clockDomainRef="t", orderedElementRefs=["f"])]
        c = codes(dft.chain_list(chains, MODES)["findings"])
        self.assertIn("ELEMENT_IN_MULTIPLE_CHAINS", c)
        self.assertIn("CHAIN_MODE_MISSING", c)

    def test_d04_fail_versus_not_run(self):
        rep = dict(results=[dict(testRef="T-A", result="fail", profile="p1", snapshot="s1")])
        self.assertEqual(dft.external_report(TESTS, rep, "p1", "s1")["rows"][0]["result"], "fail")
        self.assertEqual(dft.external_report(TESTS, dict(results=[]), "p1", "s1")["rows"][0]["result"], "notRun")
        self.assertEqual(dft.external_report(TESTS, None, "p1", "s1")["rows"][0]["result"], "notRun")

    def test_d05_old_report_is_stale_not_pass(self):
        for field, value in (("profile", "p0"), ("snapshot", "s0")):
            res = dict(testRef="T-A", result="pass", profile="p1", snapshot="s1")
            res[field] = value
            r = dft.external_report(TESTS, dict(results=[res]), "p1", "s1")
            self.assertEqual(r["rows"][0]["result"], "stale")
            self.assertIn("REPORT_STALE", codes(r["findings"]))

    def test_unknown_result_and_unplanned_test(self):
        rep = dict(results=[dict(testRef="T-A", result="ok", profile="p1", snapshot="s1"), dict(testRef="T-Z")])
        r = dft.external_report(TESTS, rep, "p1", "s1")
        self.assertEqual(r["rows"][0]["result"], "unknown")
        self.assertIn("REPORT_TEST_UNPLANNED", codes(r["findings"]))

    def test_build_view_is_version_pinned(self):
        self.assertEqual(dft.build_view(CONTRACT, None, "p1", "s1")["snapshot"], "s1")
        with self.assertRaises(ValueError):
            dft.build_view(CONTRACT, None, "p1", "s2")
        with self.assertRaises(ValueError):
            dft.build_view(CONTRACT, None, "p2", "s1")


class DftUndeterminedMarkers(unittest.TestCase):
    MARK = {"status": "unknown"}

    def test_marker_is_unknown_in_analysis_rules(self):
        self.assertEqual(d.check_clock_reset_switch(dict(clockRefs=self.MARK, resetRules=["r"]),
                                                    dict(clockRefs=["CLK"], resetRules=["r"]))["status"], d.UNKNOWN)
        self.assertEqual(d.check_scan_phases({"shift": self.MARK, "capture": self.MARK})["status"], d.UNKNOWN)
        self.assertEqual(d.check_mode_exclusion([dict(id="F", kind="functional", active=self.MARK)])["status"], d.UNKNOWN)
        self.assertEqual(d.check_atpg_config(self.MARK, {"a": 1}), d.UNKNOWN)
        self.assertEqual(d.memory_result(started=self.MARK, done=True, fail=False), d.UNKNOWN)
        self.assertEqual(d.check_memory_assignment(self.MARK, [])["status"], d.UNKNOWN)
        self.assertEqual(d.check_memory_assignment(["MEM-1"], [dict(memoryRef=self.MARK)])["status"], d.UNKNOWN)
        r = d.check_memory_assignment(["MEM-1"], [dict(memoryRef="MEM-1", algorithmRef=self.MARK)])
        self.assertEqual((r["status"], r["unknowns"][0]["code"]), (d.UNKNOWN, "ALGORITHM_UNKNOWN"))

    def test_marker_expectation_is_not_an_expectation(self):
        expectations = {event: f"exp-{event}" for event in d.MEMORY_EVENTS}
        expectations["done"] = self.MARK
        expectations["repair"] = None
        result = d.check_memory_test_expectations(expectations, repair_policy=self.MARK)
        self.assertEqual(result["events"]["done"], d.UNKNOWN)
        self.assertEqual(result["events"]["repair"], d.UNKNOWN)
        self.assertEqual(result["status"], d.UNKNOWN)

    def test_marker_in_tables_is_shown_as_unknown_and_never_crashes(self):
        rows = d.mode_table([dict(id="M1", kind="test", entryConditions=self.MARK, exitConditions=["x"],
                                  clockRefs=["CLK"], resetRules=["r"], scanEnableRule="se")])
        self.assertEqual(rows["rows"][0]["entryConditions"], "unknown")
        self.assertIn("ENTRYCONDITIONS_UNKNOWN", [f["code"] for f in rows["findings"]])
        chains = d.chain_list([dict(id="C1", orderedElementRefs=["F"], clockDomainRef=self.MARK, modeRef=self.MARK)], [])
        self.assertEqual(chains["rows"][0]["clockDomainRef"], "unknown")
        self.assertEqual(chains["rows"][0]["modeRef"], "unknown")
        self.assertIn("CHAIN_CLOCK_UNKNOWN", [f["code"] for f in chains["findings"]])
        memories = d.memory_assignment([dict(id="MEM-1")], [dict(id="T1", memoryRef=self.MARK, algorithmRef="A",
                                                                 startEvent="s", doneEvent="d", resultRule="r")])
        self.assertIn("TEST_MEMORY_UNKNOWN", [f["code"] for f in memories["findings"]])


if __name__ == "__main__":
    unittest.main()
