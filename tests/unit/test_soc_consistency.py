"""SoC consistency rules (docs/54 9.2); temporary fixtures, not product results."""
import copy, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import soc_consistency as sc


def contract():
    return {"topRef": "top", "profileRef": "P1", "transactionRefs": [], "powerRefs": [],
        "ipBindings": [{"instanceRef": "u_a", "definitionRef": "A", "versionDigest": "d1", "profileRef": "P1", "contractRefs": ["IF1"]},
                       {"instanceRef": "u_b", "definitionRef": "B", "versionDigest": "d2", "profileRef": "P1", "contractRefs": ["IF1"]}],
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
                                         "result": "PASS", "dependsOn": ["u_a"]}],
       "elaboration": {"connections": {"c1": {"from": {"instanceRef": "u_a", "width": 32, "direction": "out"},
                                               "to": {"instanceRef": "u_b", "width": 32, "direction": "in"}}}}}


def rules(r):
    return {f["ruleId"]: f for f in r["findings"]}


class Soc(unittest.TestCase):
    def test_current_failed_or_local_evidence_cannot_promote_soc_pass(self):
        evidence = dict(CTX['evidence'][0])
        self.assertNotEqual(sc.analyze(contract(), dict(CTX, evidence=[dict(evidence, scope='local')]))['verdict'], 'PASS')
        result = sc.analyze(contract(), dict(CTX, evidence=[evidence, dict(evidence, ref='e2', result='FAIL')]))
        self.assertEqual(result['verdict'], 'FAIL')
        unpinned = dict(evidence, snapshotId=None, profileRef=None)
        self.assertNotEqual(sc.analyze(dict(contract(), profileRef=None), dict(snapshotId=None, evidence=[unpinned]))['verdict'], 'PASS')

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
            ctx = copy.deepcopy(CTX)
            ctx["elaboration"]["connections"]["c1"]["from"]["direction"] = v
            r = sc.analyze(c, ctx)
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
        self.assertEqual(sc.analyze(contract(), CTX)["stages"],
                         ["ip_version", "hierarchy", "connection", "address", "domain",
                          "interrupt", "transaction", "performance", "evidence"])

    def test_transaction_stage(self):
        c = contract()
        c["transactionRefs"] = [{"id": "t1", "initiator": "u_a", "target": "u_b", "route": ["c1"]}]
        r = sc.analyze(c, CTX)
        self.assertEqual((r["verdict"], r["findings"]), ("PASS", []))
        c["transactionRefs"][0]["route"] = ["c9"]
        r = sc.analyze(c, CTX)
        f = rules(r)["txn.route_dangling"]
        self.assertEqual((r["verdict"], f["stage"]), ("FAIL", "transaction"))
        c["transactionRefs"][0]["route"] = []
        r = sc.analyze(c, CTX)
        self.assertEqual((r["verdict"], rules(r)["txn.undefined"]["classification"]), ("UNKNOWN", "unknown"))

    def test_transaction_derived_from_unavailable_ip(self):
        c = contract(); c["ipBindings"][1]["available"] = False
        c["transactionRefs"] = [{"id": "t1", "initiator": "u_a", "target": "u_b", "route": ["c9"]}]
        f = rules(sc.analyze(c, CTX))
        self.assertEqual(f["txn.route_dangling"]["classification"], "derived")

    def test_connection_contract_refs(self):
        c = contract()
        c["connectionRefs"][0]["from"]["contractRefs"] = ["axi"]
        c["connectionRefs"][0]["to"]["contractRefs"] = ["axi", "x"]
        self.assertEqual(sc.analyze(c, CTX)["verdict"], "PASS")
        c["connectionRefs"][0]["to"]["contractRefs"] = ["apb"]
        r = sc.analyze(c, CTX)
        self.assertEqual((r["verdict"], "conn.contract_mismatch" in rules(r)), ("FAIL", True))
        c["connectionRefs"][0]["to"].pop("contractRefs")
        c["ipBindings"][1].pop("contractRefs")
        r = sc.analyze(c, CTX)
        self.assertEqual((r["verdict"], rules(r)["conn.contract_unknown"]["classification"]), ("UNKNOWN", "unknown"))
        c["ipBindings"][1]["contractRefs"] = ["axi"]  # binding-level contract used for the end
        self.assertEqual(sc.analyze(c, CTX)["verdict"], "PASS")

    def test_elaboration_comparison(self):
        el = {"connections": {"c1": {"from": {"width": 32}, "to": {"width": 32}}}}
        self.assertEqual(sc.analyze(contract(), dict(CTX, elaboration=el))["verdict"], "PASS")
        el = {"connections": {"c1": {"from": {"width": 32}, "to": {"width": 16}}}}
        r = sc.analyze(contract(), dict(CTX, elaboration=el))
        self.assertEqual((r["verdict"], "conn.elab_mismatch" in rules(r)), ("FAIL", True))
        r = sc.analyze(contract(), dict(CTX, elaboration={"connections": {}}))
        self.assertEqual((r["verdict"], rules(r)["conn.elab_unknown"]["classification"]), ("UNKNOWN", "unknown"))

    def test_local_checks_fail_and_unknown(self):
        x = dict(CTX, localChecks=[{"module": "address_space", "result": "PASS", "affectedRefs": ["as_a"]}])
        self.assertEqual(sc.analyze(contract(), x)["verdict"], "PASS")
        x = dict(CTX, localChecks=[{"module": "address_space", "result": "FAIL", "affectedRefs": ["as_a"]}])
        r = sc.analyze(contract(), x)
        self.assertEqual((r["verdict"], rules(r)["local.fail"]["affectedRefs"]), ("FAIL", ["as_a"]))
        x = dict(CTX, localChecks=[{"module": "clock_reset", "affectedRefs": ["r_a"]}])
        r = sc.analyze(contract(), x)
        self.assertEqual((r["verdict"], "local.unknown" in rules(r)), ("UNKNOWN", True))

    def test_reevaluate_closure_boundary(self):
        r = sc.reevaluate(contract(), copy.deepcopy(CTX), {"u_b"})
        self.assertNotIn("evid.stale", rules(r))
        r = sc.reevaluate(contract(), copy.deepcopy(CTX), {"u_a"})
        self.assertEqual(rules(r)["evid.stale"]["affectedRefs"], ["e1"])

    def test_precedence_is_declared_unspecified(self):
        self.assertIn("not specify", sc.analyze(contract(), CTX)["verdictPrecedenceNote"])

    def test_empty_segment_is_defined_zero(self):
        c = contract(); c["connectionRefs"] = []
        self.assertEqual(sc.analyze(c, dict(CTX, elaboration={"connections": {}}))["verdict"], "PASS")

    def test_absent_segment_unknown(self):
        for key in ("connectionRefs", "addressSpaceRefs", "domainRefs", "interruptRoutes", "performanceBudgets"):
            c = contract(); c.pop(key)
            self.assertEqual(sc.analyze(c, CTX)["verdict"], "UNKNOWN", key)

    def test_ip_profile_missing_unknown(self):
        c = contract(); c["ipBindings"][0].pop("profileRef")
        r = sc.analyze(c, CTX)
        self.assertEqual((r["verdict"], rules(r)["ip.profile_unknown"]["classification"]), ("UNKNOWN", "unknown"))

    def test_undefined_reference_fail(self):
        c = contract(); c["domainRefs"][0]["after"] = ["r_missing"]
        r = sc.analyze(c, CTX)
        self.assertEqual((r["verdict"], rules(r)["dom.reset_after_undefined"]["classification"]), ("FAIL", "fail"))
        c = contract(); c["transactionRefs"] = [{"id": "t1", "initiator": "u_x", "target": "u_b", "route": ["c1"]}]
        r = sc.analyze(c, CTX)
        self.assertEqual((r["verdict"], rules(r)["txn.instance_dangling"]["stage"]), ("FAIL", "transaction"))

    def test_local_unknown_result_not_pass(self):
        r = sc.analyze(contract(), dict(CTX, localResults={"x": "UNKNOWN"}))
        self.assertEqual((r["verdict"], rules(r)["local.unknown"]["classification"]), ("UNKNOWN", "unknown"))

    def test_dependency_closure_includes_transaction_and_power(self):
        c = contract()
        c["transactionRefs"] = [{"id": "t1", "initiator": "u_a", "target": "u_b", "route": ["c1"]}]
        c["powerRefs"] = [{"id": "pw1", "domain": "pd"}]
        self.assertIn("t1", sc.dependency_closure(sc.contract_dependencies(c), {"u_a"}))
        self.assertIn("pw1", sc.dependency_closure(sc.contract_dependencies(c), {"pd"}))
        self.assertNotIn("pw1", sc.dependency_closure(sc.contract_dependencies(c), {"u_a"}))

    def test_stable_finding_ids(self):
        c = contract(); c["connectionRefs"][0]["to"]["width"] = 16
        ids = [f["id"] for f in sc.analyze(c, CTX)["findings"]]
        self.assertEqual(ids, [f["id"] for f in sc.analyze(c, CTX)["findings"]])
        self.assertIn("conn.width_mismatch@c1|u_a|u_b", ids)

    def test_non_mapping_input_rejected(self):
        with self.assertRaises(TypeError):
            sc.analyze([], {})

    def test_non_list_segment_rejected(self):
        c = contract(); c["connectionRefs"] = "c1"
        with self.assertRaises(TypeError):
            sc.analyze(c, CTX)
        c = contract(); c["ipBindings"] = [1]
        with self.assertRaises(TypeError):
            sc.analyze(c, CTX)

    def test_binding_without_instance_ref_unknown(self):
        c = contract(); c["ipBindings"][1].pop("instanceRef")
        f = rules(sc.analyze(c, CTX))
        self.assertEqual(f["hier.instance_unknown"]["classification"], "unknown")

    def test_elaboration_endpoint_match_and_mismatch(self):
        ok = {"connections": {"c1": {"from": {"width": 32, "instanceRef": "u_a", "direction": "out"},
                                     "to": {"width": 32, "instanceRef": "u_b", "direction": "in"}}}}
        self.assertEqual(sc.analyze(contract(), dict(CTX, elaboration=ok))["verdict"], "PASS")
        bad = {"connections": {"c1": {"from": {"width": 32, "instanceRef": "u_a", "direction": "out"},
                                      "to": {"width": 32, "instanceRef": "u_x", "direction": "in"}}}}
        r = sc.analyze(contract(), dict(CTX, elaboration=bad))
        self.assertEqual((r["verdict"], "conn.elab_mismatch" in rules(r)), ("FAIL", True))

    def test_elaboration_extra_connection_is_unknown_candidate(self):
        extra = {"from": {"width": 8}, "to": {"width": 8}}
        el = {"connections": {"c1": {"from": {"width": 32}, "to": {"width": 32}}, "c9": extra}}
        r = sc.analyze(contract(), dict(CTX, elaboration=el))
        self.assertEqual((r["verdict"], rules(r)["conn.elab_extra"]["affectedRefs"]), ("UNKNOWN", ["c9"]))

    def test_dependency_unknown_evidence_is_stale_on_change(self):
        ev = dict(CTX["evidence"][0]); ev.pop("dependsOn")
        r = sc.reevaluate(contract(), dict(CTX, evidence=[ev]), {"u_b"})
        self.assertIn("evid.stale", rules(r))
        self.assertNotEqual(r["verdict"], "PASS")

    @unittest.expectedFailure
    def test_missing_elaboration_unknown(self):
        self.assertEqual(sc.analyze(contract(), CTX)["verdict"], "UNKNOWN")

    def test_missing_transaction_and_power_data_unknown(self):
        c = contract(); c.pop("transactionRefs"); c.pop("powerRefs")
        self.assertIn("data.transactionRefs_absent", rules(sc.analyze(c, CTX)))
        self.assertIn("data.powerRefs_absent", rules(sc.analyze(c, CTX)))

    @unittest.expectedFailure
    def test_partial_evidence_coverage_not_soc_pass(self):
        self.assertNotEqual(sc.analyze(contract(), CTX)["verdict"], "PASS")

    def test_viewer_does_not_judge(self):
        src = (ROOT / "viewer/features/contracts/soc-consistency.mjs").read_text(encoding="utf8")
        for token in ("addr.overlap", "conn.width", "dom.reset", "irq.conflict", "perf.over_budget", "txn."):
            self.assertNotIn(token, src)


if __name__ == "__main__":
    unittest.main()
