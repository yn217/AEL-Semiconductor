"""SoC consistency rules (docs/54 9.2); temporary fixtures, not product results."""
import copy, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
import soc_consistency as sc


def contract():
    return {"topRef": "top", "profileRef": "P1",
        "ipBindings": [{"instanceRef": "u_a", "definitionRef": "A", "versionDigest": "d1", "profileRef": "P1"},
                       {"instanceRef": "u_b", "definitionRef": "B", "versionDigest": "d2", "profileRef": "P1"}],
        "connectionRefs": [{"id": "c1",
                            "from": {"instanceRef": "u_a", "width": 32, "direction": "out", "resetDomain": "rd"},
                            "to": {"instanceRef": "u_b", "width": 32, "direction": "in", "resetDomain": "rd"}}],
        "addressSpaceRefs": [{"id": "as_a", "instanceRef": "u_a", "base": 0, "size": 0x1000},
                             {"id": "as_b", "instanceRef": "u_b", "base": 0x1000, "size": 0x1000}],
        "domainRefs": [{"instanceRef": "u_a", "clock": "clk", "resetRef": "r_a", "after": []},
                       {"instanceRef": "u_b", "clock": "clk", "resetRef": "r_b", "after": ["r_a"]}],
        "interruptRoutes": [{"id": "i1", "source": "u_a", "target": "intc", "line": 1},
                            {"id": "i2", "source": "u_b", "target": "intc", "line": 2}],
        "performanceBudgets": [{"id": "p1", "budget": 10, "measured": 8}]}


CTX = {"snapshotId": "S1", "evidence": [{"ref": "e1", "snapshotId": "S1", "profileRef": "P1",
                                         "result": "PASS", "dependsOn": ["u_a"]}]}


def rules(r):
    return {f["ruleId"]: f for f in r["findings"]}


class Soc(unittest.TestCase):
    def test_clean_pass(self):
        r = sc.analyze(contract(), CTX)
        self.assertEqual((r["verdict"], r["findings"]), ("PASS", []))

    def test_local_pass_not_promoted(self):
        r = sc.analyze(contract(), {"snapshotId": "S1", "localResults": {"x": "PASS"}})
        self.assertEqual(r["verdict"], "UNKNOWN")
        r = sc.analyze(contract(), {"snapshotId": "S1", "evidence": [
            {"ref": "e", "snapshotId": "S0", "profileRef": "P1", "result": "PASS"}]})
        self.assertNotEqual(r["verdict"], "PASS")
        self.assertIn("evid.stale", rules(r))
        self.assertTrue(r["promotionNote"])

    def test_width_mismatch_and_unknown(self):
        c = contract(); c["connectionRefs"][0]["to"]["width"] = 16
        self.assertEqual(sc.analyze(c, CTX)["verdict"], "FAIL")
        c["connectionRefs"][0]["to"].pop("width")
        r = sc.analyze(c, CTX)
        self.assertEqual(rules(r)["conn.width_unknown"]["classification"], "unknown")
        self.assertEqual(r["verdict"], "UNKNOWN")

    def test_direction_match_mismatch_unknown(self):
        self.assertNotIn("conn.direction_mismatch", rules(sc.analyze(contract(), CTX)))
        c = contract(); c["connectionRefs"][0]["to"]["direction"] = "out"
        r = sc.analyze(c, CTX)
        self.assertEqual(rules(r)["conn.direction_mismatch"]["classification"], "fail")
        self.assertEqual(r["verdict"], "FAIL")
        for v in (None, "inout"):
            c = contract(); c["connectionRefs"][0]["from"]["direction"] = v
            r = sc.analyze(c, CTX)
            self.assertEqual(rules(r)["conn.direction_unknown"]["classification"], "unknown")
            self.assertEqual(r["verdict"], "UNKNOWN")

    def test_clock_domain_match_mismatch_unknown(self):
        self.assertEqual(sc.analyze(contract(), CTX)["findings"], [])
        c = contract(); c["domainRefs"][1]["clock"] = "clk2"
        r = sc.analyze(c, CTX)
        self.assertEqual(rules(r)["conn.clock_domain_mismatch"]["classification"], "fail")
        self.assertEqual(r["verdict"], "FAIL")
        c = contract(); c["domainRefs"][1]["clock"] = None
        r = sc.analyze(c, CTX)
        self.assertIn("conn.clock_domain_unknown", rules(r))
        self.assertEqual(r["verdict"], "UNKNOWN")

    def test_reset_domain_match_mismatch_unknown(self):
        c = contract(); c["connectionRefs"][0]["to"]["resetDomain"] = "rd2"
        r = sc.analyze(c, CTX)
        self.assertEqual(rules(r)["conn.reset_domain_mismatch"]["classification"], "fail")
        self.assertEqual(r["verdict"], "FAIL")
        c = contract(); c["connectionRefs"][0]["to"].pop("resetDomain")
        r = sc.analyze(c, CTX)
        self.assertEqual(rules(r)["conn.reset_domain_unknown"]["classification"], "unknown")
        self.assertNotEqual(r["verdict"], "PASS")

    def test_address_overlap_and_boundary(self):
        c = contract(); c["addressSpaceRefs"][1]["base"] = 0xFFF
        self.assertIn("addr.overlap", rules(sc.analyze(c, CTX)))
        self.assertNotIn("addr.overlap", rules(sc.analyze(contract(), CTX)))  # adjacent ok
        c["addressSpaceRefs"][1]["size"] = 0
        self.assertIn("addr.undefined", rules(sc.analyze(c, CTX)))

    def test_reset_cycle(self):
        c = contract(); c["domainRefs"][0]["after"] = ["r_b"]
        self.assertIn("dom.reset_order_conflict", rules(sc.analyze(c, CTX)))

    def test_irq_conflict_and_perf(self):
        c = contract(); c["interruptRoutes"][1]["line"] = 1
        c["performanceBudgets"][0]["measured"] = 11
        r = rules(sc.analyze(c, CTX))
        self.assertIn("irq.conflict", r); self.assertIn("perf.over_budget", r)
        c["performanceBudgets"][0]["measured"] = None
        self.assertIn("perf.unknown", rules(sc.analyze(c, CTX)))

    def test_unavailable_ip_partial_and_derived(self):
        c = contract(); c["ipBindings"][1]["available"] = False
        c["connectionRefs"][0]["to"]["width"] = 16
        r = sc.analyze(c, CTX)
        f = rules(r)
        self.assertEqual(f["ip.unavailable"]["classification"], "partial")
        self.assertEqual(f["conn.width_mismatch"]["classification"], "derived")
        self.assertEqual(f["conn.width_mismatch"]["dependencyRefs"], [f["ip.unavailable"]["id"]])
        c["connectionRefs"][0]["to"]["width"] = 32
        self.assertEqual(sc.analyze(c, CTX)["verdict"], "PARTIAL")

    def test_profile_mismatch_and_missing_version(self):
        c = contract(); c["ipBindings"][0]["profileRef"] = "P2"
        self.assertIn("ip.profile_mismatch", rules(sc.analyze(c, CTX)))
        c = contract(); c["ipBindings"][0].pop("versionDigest")
        self.assertEqual(sc.analyze(c, CTX)["verdict"], "UNKNOWN")

    def test_empty_contract_unknown(self):
        self.assertEqual(sc.analyze({}, {})["verdict"], "UNKNOWN")

    def test_closure_and_reevaluate_stale_evidence(self):
        c = contract()
        cl = sc.dependency_closure(sc.contract_dependencies(c), {"u_a"})
        self.assertTrue({"u_a", "c1", "as_a", "r_a", "r_b", "i1"} <= cl)
        self.assertNotIn("p1", cl)
        r = sc.reevaluate(c, copy.deepcopy(CTX), {"u_a"})
        self.assertNotEqual(r["verdict"], "PASS")
        self.assertIn("u_a", r["staleRefs"])
        self.assertIn("evid.stale", rules(sc.analyze(c, dict(CTX, evidence=[dict(CTX["evidence"][0], snapshotId=None)]))))

    def test_stage_order(self):
        self.assertEqual(sc.analyze(contract(), CTX)["stages"][:3], ["ip_version", "hierarchy", "connection"])


if __name__ == "__main__":
    unittest.main()
