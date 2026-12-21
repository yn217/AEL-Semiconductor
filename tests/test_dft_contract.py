"""#363 docs/49 §9.4/§9.5 DFT-D01..D05 on small provisional fixtures. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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


class Dft(unittest.TestCase):
    def test_d01_unassigned_memory(self):
        r = dft.memory_assignment(MEMS, TESTS)
        self.assertEqual([x["status"] for x in r["rows"]], ["assigned", "unassigned"])
        self.assertIn("MEMORY_UNASSIGNED", codes(r["findings"]))

    def test_out_of_scope_must_be_declared(self):
        r = dft.memory_assignment([dict(id="X", outOfScope=True)], [])
        self.assertEqual(r["rows"][0]["status"], "outOfScope")
        self.assertEqual(r["findings"], [])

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


if __name__ == "__main__":
    unittest.main()
