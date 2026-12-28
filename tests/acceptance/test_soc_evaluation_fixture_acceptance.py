"""Acceptance tests for docs/99 (SYS-99-01..04, SOCFX-D01..D07), issue #563.

Expected values are hand-written from the spec text, not copied from outputs.
Items that need a product not yet implemented (examples/soc_eval fixture,
manifest/mutation runner, credit ledger) fail explicitly; they are not skipped.
"""
import copy, importlib, json, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import soc_evaluation_fixture as fx
import soc_consistency as sc
import transaction_ordering as to

FIXTURE_ROOT = ROOT / "examples" / "soc_eval"


def need_fixture_product(tc, what):
    """Fail (never skip) when the SoC fixture product pieces are absent."""
    try:
        return importlib.import_module("soc_eval_fixture")
    except ImportError:
        tc.fail("NOT IMPLEMENTED: soc_eval_fixture (%s); examples/soc_eval exists=%s"
                % (what, FIXTURE_ROOT.is_dir()))


def contract():
    # This isolated two-instance control declares no address, interrupt, power,
    # transaction or performance records. Omission would mean unexamined data.
    return {"topRef": "sael_eval_soc", "profileRef": "P1", "addressSpaceRefs": [],
        "interruptRoutes": [], "transactionRefs": [], "powerRefs": [], "performanceBudgets": [],
        "ipBindings": [{"instanceRef": "u_dma", "definitionRef": "dma", "versionDigest": "d1", "profileRef": "P1"},
                       {"instanceRef": "u_arb", "definitionRef": "axi_write_arbiter", "versionDigest": "d2", "profileRef": "P1"}],
        "connectionRefs": [{"id": "c1", "from": {"instanceRef": "u_dma", "width": 32, "direction": "out", "resetDomain": "rd"},
                            "to": {"instanceRef": "u_arb", "width": 32, "direction": "in", "resetDomain": "rd"}}],
        "domainRefs": [{"instanceRef": "u_dma", "clock": "clk", "resetRef": "r_dma", "after": []},
                       {"instanceRef": "u_arb", "clock": "clk", "resetRef": "r_arb", "after": ["r_dma"]}]}


CTX = {"snapshotId": "S1", "evidence": [{"ref": "e1", "snapshotId": "S1", "profileRef": "P1", "result": "PASS"}]}
ORDER_CONTRACT = {"acceptEvent": "aw", "responseEvent": "b", "resetRule": "flush",
                  "orderingRules": [{"scope": "same_id", "relation": "in_order"}]}


def rule_ids(r):
    return {f["ruleId"] for f in r["findings"]}


class Baseline(unittest.TestCase):
    def test_clean_control_has_no_false_alarm(self):
        r = sc.analyze(contract(), CTX)
        self.assertEqual((r["verdict"], r["findings"]), ("PASS", []))


class WidthMismatch(unittest.TestCase):  # SOCFX-D03
    def test_pair(self):
        self.assertNotIn("conn.width_mismatch", rule_ids(sc.analyze(contract(), CTX)))
        c = contract(); c["connectionRefs"][0]["to"]["width"] = 64
        r = sc.analyze(c, CTX)
        self.assertEqual(r["verdict"], "FAIL")
        f = [f for f in r["findings"] if f["ruleId"] == "conn.width_mismatch"]
        self.assertEqual(len(f), 1)
        self.assertEqual(set(f[0]["affectedRefs"]), {"c1", "u_dma", "u_arb"})
        self.assertEqual(rule_ids(r), {"conn.width_mismatch"})  # single mutation, single cause


class ResetOrder(unittest.TestCase):  # SOCFX-D04
    def test_pair(self):
        # Spec: u_arb must be released after r_dma. Mutation drops that ordering.
        required = {"r_arb": ["r_dma"]}
        def missing(c):
            have = {d["resetRef"]: set(d["after"]) for d in c["domainRefs"]}
            return [(r, a) for r, afters in required.items() for a in afters if a not in have.get(r, set())]
        self.assertEqual(missing(contract()), [])
        c = contract(); c["domainRefs"][1]["after"] = []
        self.assertEqual(missing(c), [("r_arb", "r_dma")])  # oracle side
        ctx = dict(CTX, requiredResetOrder=required)
        self.assertNotIn("dom.reset_order_conflict", rule_ids(sc.analyze(contract(), ctx)))
        r = sc.analyze(c, ctx)
        self.assertIn("dom.reset_order_conflict", rule_ids(r),
                      "Required reset ordering must be checked against the specification")


class CreditAndOrdering(unittest.TestCase):  # SOCFX-D05
    def test_ordering_pair(self):
        ok = [{"kind": "aw", "id": "1", "time": 1}, {"kind": "aw", "id": "1", "time": 2},
              {"kind": "b", "id": "1", "time": 3, "acceptSequence": 1},
              {"kind": "b", "id": "1", "time": 4, "acceptSequence": 2}]
        bad = copy.deepcopy(ok); bad[2]["acceptSequence"], bad[3]["acceptSequence"] = 2, 1
        codes = lambda ev: {f["code"] for f in to.analyze_ordering(ORDER_CONTRACT, ev, True)["findings"]
                            if f["status"] == "violation"}
        self.assertEqual(codes(ok), set())
        self.assertEqual(codes(bad), {"same_id_order_violation"})

    def test_credit_leak_pair(self):
        ev = [{"vc": "0", "op": "consume"}, {"vc": "0", "op": "release"}]
        mk = lambda: {"0": fx.CreditLedger(4), "1": fx.CreditLedger(4)}
        self.assertEqual(fx.credit_findings(mk(), ev), [])
        self.assertEqual(fx.credit_findings(mk(), ev[:1]), [{"code": "credit_leak", "vc": "0", "leaked": 1}])
        self.assertEqual([f["code"] for f in fx.credit_findings(mk(), ev + ev[1:])], ["credit_double_return"])

    def test_credit_and_ordering_are_distinct_findings(self):
        mk = lambda: {"0": fx.CreditLedger(4)}
        leak = fx.credit_findings(mk(), [{"vc": "0", "op": "consume"}])
        order = [{"op": "request", "id": "1", "tag": "a"}, {"op": "request", "id": "1", "tag": "b"},
                 {"op": "respond", "id": "1", "tag": "b"}]
        self.assertEqual({f["code"] for f in leak}, {"credit_leak"})
        self.assertEqual({f["code"] for f in fx.ordering_findings(order)}, {"ordering_violation"})
        self.assertEqual(fx.credit_findings(mk(), []), [])
        self.assertEqual(fx.ordering_findings(order[:2]), [])


class SnapshotProfileMixing(unittest.TestCase):  # SYS-99-02
    def test_pair(self):
        self.assertNotIn("evid.stale", rule_ids(sc.analyze(contract(), CTX)))
        for field, val in (("snapshotId", "S0"), ("profileRef", "P2")):
            ev = dict(CTX["evidence"][0], **{field: val})
            r = sc.analyze(contract(), {"snapshotId": "S1", "evidence": [ev]})
            self.assertIn("evid.stale", rule_ids(r), field)
            self.assertNotEqual(r["verdict"], "PASS", field)


class UnsupportedExplicit(unittest.TestCase):  # SYS-99-03 (part)
    def test_unavailable_ip_is_partial_not_pass(self):
        c = contract(); c["ipBindings"][1]["available"] = False
        r = sc.analyze(c, CTX)
        self.assertEqual(r["verdict"], "PARTIAL")
        self.assertIn("ip.unavailable", rule_ids(r))

    def test_failed_run_protects_canonical_sources(self):
        arts, base, mut, patches = mutation_setup()
        def boom(m):
            raise RuntimeError("tool crashed")
        r = fx.run_protected(arts, base, mut, patches, boom)
        self.assertEqual((r["status"], r["sourcesUnchanged"]), ("aborted", True))
        self.assertEqual(arts, mutation_setup()[0])
        bad = dict(mut, baseDigest="sha256:0")
        r = fx.run_protected(arts, base, bad, patches, lambda m: "x")
        self.assertEqual((r["status"], r["sourcesUnchanged"]), ("aborted", True))
        ok = fx.run_protected(arts, base, mut, patches, lambda m: m["a.sv"])
        self.assertEqual((ok["status"], ok["result"], ok["sourcesUnchanged"]), ("ran", "w=64", True))


def mutation_setup():
    arts = {"a.sv": "w=32"}
    base = fx.freeze_baseline(arts)
    mut = {"id": "M1", "baseDigest": base["artifactDigests"]["a.sv"], "targetArtifactRef": "a.sv",
           "patchRef": "p1", "expectedFindingRefs": ["conn.width_mismatch"], "negativeControlRef": "ctl"}
    return arts, base, mut, {"p1": {"find": "32", "replace": "64"}}


class ProductPending(unittest.TestCase):
    def test_socfx_d01_manifest_inventory(self):
        self.assertEqual(fx.inventory(FIXTURE_ROOT), {"missing": [], "status": "complete"})
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "specs").mkdir()
            inv = fx.inventory(d)
            self.assertEqual(inv["status"], "incomplete")
            self.assertIn("rtl", inv["missing"])
            self.assertFalse((Path(d) / "rtl").exists())

    def test_socfx_d02_baseline_and_single_mutation(self):
        arts, base, mut, patches = mutation_setup()
        mutated = fx.apply_mutation(arts, base, mut, patches)
        self.assertEqual((arts["a.sv"], mutated["a.sv"]), ("w=32", "w=64"))
        with self.assertRaisesRegex(ValueError, "multiple_mutations_not_allowed"):
            fx.apply_mutation(arts, base, [mut, mut], patches)
        with self.assertRaises(ValueError):
            fx.apply_mutation({"a.sv": "w=33"}, base, mut, patches)

    def test_socfx_d06_spec_gap_vs_run_fail(self):
        manifest = json.loads((FIXTURE_ROOT / "manifest.json").read_text(encoding="utf-8"))
        gaps = [i["item"] for i in fx.open_items_as_unknown(manifest)]
        self.assertIn("BR-WIDTH", gaps)
        self.assertEqual(fx.classify_outcome(gaps, [])["verdict"], "unknown")
        self.assertEqual(fx.classify_outcome([], [])["verdict"], "no_findings")
        r = fx.classify_outcome(gaps, ["conn.width_mismatch"])
        self.assertEqual((r["verdict"], r["runFailures"], r["specGaps"]), ("FAIL", ["conn.width_mismatch"], gaps))
        text = (FIXTURE_ROOT / "specs" / "bridge-contract.md").read_text(encoding="utf-8")
        self.assertEqual(fx.width_judgement(fx.bridge_statuses(text), 32, 32)["status"], "unknown")

    def test_socfx_d07_not_run_and_demo_excluded(self):
        items = [{"id": "a", "status": "not_run"}, {"id": "b", "status": "not_implemented"},
                 {"id": "c", "status": "DEMO"}, {"id": "d", "status": "pass"},
                 {"id": "e", "status": "pass", "executionRef": "ev/e.json"}, {"id": "f", "status": "weird"}]
        r = fx.achievement_summary(items)
        self.assertEqual(r["achieved"], ["e"])
        self.assertEqual([x["id"] for x in r["excluded"]], ["a", "b", "c"])
        self.assertEqual(r["unknown"], ["d", "f"])
        m = json.loads((FIXTURE_ROOT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(fx.achievement_summary(m["oracleRefs"] + m["mutationRefs"])["achieved"], [])

    def test_sys_99_01_each_fault_alone_and_demo_distinct(self):
        mut = {"id": "M1", "expectedFindingRefs": ["conn.width_mismatch"]}
        hit = [{"ref": "conn.width_mismatch", "kind": "static_spec"}]
        r = fx.evaluate_detection(mut, hit, [])
        self.assertEqual((r["status"], r["negativeControlClean"]), ("detected", True))
        r = fx.evaluate_detection(mut, hit, [{"ref": "noise", "kind": "runtime_fail"}])
        self.assertEqual((r["negativeControlClean"], [f["ref"] for f in r["falsePositives"]]), (False, ["noise"]))
        self.assertEqual(fx.evaluate_detection(mut, None, [])["status"], "unknown")
        self.assertEqual(fx.achievement_summary([{"id": "x", "status": "DEMO"}])["achieved"], [])

    def test_sys_99_04_oracle_repro_and_evidence_stored(self):
        oracles = fx.load_oracles(FIXTURE_ROOT / "oracles")
        o = oracles["functional"][0]
        r = fx.run_oracle(o)
        self.assertEqual(r["status"], "match")
        self.assertEqual(r["reproduce"]["stimuli"], o["stimuli"])
        with tempfile.TemporaryDirectory() as d:
            p = fx.store_evidence(d, r)
            self.assertEqual(json.loads(p.read_text(encoding="utf-8"))["reproduce"], r["reproduce"])
        pending = {"id": o["id"], "status": "not_run"}
        self.assertEqual(fx.achievement_summary([pending])["achieved"], [])


class IndependentAcceptanceMap(unittest.TestCase):
    def test_socfx_oracles_cover_each_acceptance_id(self):
        cases = json.loads((ROOT / "tests/contracts/soc-evaluation-oracles.json").read_text(encoding="utf-8"))["cases"]
        self.assertEqual({c["id"] for c in cases}, {f"SOCFX-D0{i}" for i in range(1, 8)})
        for case in cases:
            self.assertTrue(case["expected"] and case["tests"])
            for reference in case["tests"]:
                cls, method = reference.split(".", 1)
                self.assertTrue(method.startswith("test_") and callable(getattr(globals().get(cls), method, None)), reference)


if __name__ == "__main__":
    unittest.main()
