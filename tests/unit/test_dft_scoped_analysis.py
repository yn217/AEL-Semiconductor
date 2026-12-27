"""#361: scoped §9.2 analysis reuses Core rules without accepting stale evidence."""
import unittest

from sael.core.dft_scoped_analysis import analyze_dft


def observation():
    return dict(
        snapshot="S1", profile="P1",
        modes=[dict(id="F", kind="functional", active=True, clockRefs=["clk"], resetRules=["rst"]),
               dict(id="T", kind="test", active=False, clockRefs=["tclk"], resetRules=["trst"])],
        modeSwitch=dict(functionalRef="F", testRef="T"),
        phaseExpectations=dict(shift="serial", capture="parallel"),
        targetMemories=["M1", "M2"],
        assignments=[dict(memoryRef="M1", algorithmRef="A"), dict(memoryRef="M2", algorithmRef="A")],
        memoryExpectations=dict(start="start", done="done", fail="fail", repair="repair", recovery_init="init"),
        repairPolicy="repair",
        coverage=[dict(kind="atpg", value=98), dict(kind="functional", value=70)])


def analyze(data):
    return analyze_dft(data, snapshot="S1", profile="P1")


class DftScopedAnalysisTest(unittest.TestCase):
    def test_current_rules_remain_independent(self):
        result = analyze(observation())
        self.assertEqual(result["status"], "ok")
        checks = result["checks"]
        self.assertEqual(len(checks["clockReset"]["switches"]), 2)
        self.assertEqual(checks["coverage"]["groups"]["atpg"][0]["value"], 98)
        self.assertEqual(checks["coverage"]["groups"]["functional"][0]["value"], 70)
        self.assertNotIn("combined", checks["coverage"])

    def test_faults_are_reported_separately(self):
        data = observation()
        data["modes"][1]["active"] = True
        data["phaseExpectations"]["capture"] = "serial"
        data["assignments"].pop()
        del data["memoryExpectations"]["recovery_init"]
        result = analyze(data)
        self.assertEqual(result["status"], "violation")
        checks = result["checks"]
        self.assertEqual(checks["modeExclusion"]["findings"][0]["code"], "MODE_NOT_EXCLUSIVE")
        self.assertEqual(checks["scanPhases"]["findings"][0]["code"], "PHASES_NOT_DISTINGUISHED")
        self.assertEqual(checks["memoryAssignment"]["findings"][0]["memoryRef"], "M2")
        self.assertEqual(checks["memoryExpectations"]["events"]["recovery_init"], "unknown")

    def test_missing_and_ambiguous_inputs_are_unknown(self):
        data = observation()
        data["modes"].append(dict(data["modes"][1]))
        del data["targetMemories"]
        del data["coverage"]
        checks = analyze(data)["checks"]
        for key in ("clockReset", "memoryAssignment", "coverage"):
            self.assertEqual(checks[key]["status"], "unknown")
        self.assertEqual(analyze(data)["status"], "unknown")

    def test_scope_mismatch_never_evaluates_as_current(self):
        for key in ("snapshot", "profile"):
            data = observation()
            data[key] = "old"
            result = analyze(data)
            self.assertEqual(result["status"], "stale")
            self.assertTrue(all(c["status"] == "unknown" for c in result["checks"].values()))
        self.assertEqual(analyze_dft(observation(), snapshot=None, profile="P1")["status"], "unknown")

    def test_unknown_coverage_is_not_zero_or_pass(self):
        data = observation()
        data["coverage"] = [dict(kind="atpg", value=dict(status="unknown"))]
        self.assertEqual(analyze(data)["checks"]["coverage"]["status"], "unknown")
        data["coverage"] = []
        self.assertEqual(analyze(data)["checks"]["coverage"]["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
