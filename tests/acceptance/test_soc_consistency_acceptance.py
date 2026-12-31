"""docs/54 section 7 / 9.5 acceptance (54-AT-01..05, SOC-D01..D05).

Fixtures are temporary and spec-independent: expectations are written by hand from the
fixture design (widths, address ranges, reset order), not copied from analyze() output.
Not product execution results; independent review is still required.
"""
import json, shutil, subprocess, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import soc_consistency as sc


def contract():
    return {"topRef": "top", "profileRef": "P1",
        "ipBindings": [{"instanceRef": "u_a", "definitionRef": "A", "versionDigest": "d1", "profileRef": "P1", "contractRefs": ["IF"]},
                       {"instanceRef": "u_b", "definitionRef": "B", "versionDigest": "d2", "profileRef": "P1", "contractRefs": ["IF"]}],
        "connectionRefs": [{"id": "c1", "sourceAnchors": [{"instanceRef": "u_a", "role": "spec", "anchorId": "A1"}],
                            "from": {"instanceRef": "u_a", "width": 32, "direction": "out", "resetDomain": "rd"},
                            "to": {"instanceRef": "u_b", "width": 32, "direction": "in", "resetDomain": "rd"}}],
        "addressSpaceRefs": [{"id": "as_a", "instanceRef": "u_a", "base": 0x0, "size": 0x1000},
                             {"id": "as_b", "instanceRef": "u_b", "base": 0x1000, "size": 0x1000}],
        "domainRefs": [{"instanceRef": "u_a", "clock": "clk", "resetRef": "r_a", "after": []},
                       {"instanceRef": "u_b", "clock": "clk", "resetRef": "r_b", "after": ["r_a"]}],
        "interruptRoutes": [], "performanceBudgets": [], "transactionRefs": [], "powerRefs": []}


def ctx(snap="S1", prof="P1"):
    return {"snapshotId": "S1", "evidence": [{"ref": "e1", "snapshotId": snap, "profileRef": prof,
                                              "result": "PASS", "dependsOn": ["u_a"]}],
            "elaboration": {"connections": {"c1": {
                "from": {"instanceRef": "u_a", "width": 32, "direction": "out"},
                "to": {"instanceRef": "u_b", "width": 32, "direction": "in"}}}}}


def run(c, x=None):
    if x is None:
        x = ctx()
        # These cases isolate contract consistency; the elaboration fixture describes
        # the same endpoints. Elaboration mismatch has separate targeted tests.
        x["elaboration"]["connections"] = {k["id"]: {side: dict(k[side]) for side in ("from", "to")}
                                            for k in c.get("connectionRefs", [])}
    r = sc.analyze(c, x)
    return r, {f["ruleId"]: f for f in r["findings"]}


class Acceptance(unittest.TestCase):
    def test_at01_normal_and_boundary(self):
        r, f = run(contract())
        self.assertEqual((r["verdict"], f), ("PASS", {}))
        c = contract(); c["addressSpaceRefs"][1]["base"] = 0x1000  # adjacent: end exclusive
        self.assertNotIn("addr.overlap", run(c)[1])
        c["addressSpaceRefs"][1]["base"] = 0x0FFF  # one byte overlap
        self.assertIn("addr.overlap", run(c)[1])

    def test_at02_fault_injection_with_evidence(self):
        c = contract(); c["connectionRefs"][0]["to"]["width"] = 64
        c["addressSpaceRefs"][1]["base"] = 0x800
        c["domainRefs"][0]["after"] = ["r_b"]
        r, f = run(c)
        self.assertEqual(r["verdict"], "FAIL")
        self.assertEqual(set(f), {"conn.width_mismatch", "addr.overlap", "dom.reset_order_conflict"})
        self.assertIn("32 != 64", f["conn.width_mismatch"]["detail"])
        self.assertEqual(f["conn.width_mismatch"]["sourceAnchors"][0]["anchorId"], "A1")
        self.assertEqual(set(f["addr.overlap"]["affectedRefs"]), {"as_a", "as_b", "u_a", "u_b"})
        self.assertIn("0x800", f["addr.overlap"]["detail"])
        self.assertIn("r_a", f["dom.reset_order_conflict"]["detail"])

    def test_at03_unknown_vs_zero_vs_partial(self):
        c = contract(); c["connectionRefs"][0]["to"].pop("width")
        r, f = run(c)
        self.assertEqual((r["verdict"], f["conn.width_unknown"]["classification"]), ("UNKNOWN", "unknown"))
        c = contract(); c["connectionRefs"][0]["to"]["width"] = 0  # defined 0 is a value, not unknown
        r, f = run(c)
        self.assertEqual((r["verdict"], "conn.width_unknown" in f, "conn.width_mismatch" in f), ("FAIL", False, True))
        c = contract(); c["addressSpaceRefs"][0]["size"] = None
        self.assertEqual(run(c)[1]["addr.undefined"]["classification"], "unknown")
        self.assertEqual(run({}, {})[0]["verdict"], "UNKNOWN")

    def test_at04_gui_bidirectional_navigation_logic(self):
        node = shutil.which("node")
        self.assertIsNotNone(node, "node required; browser E2E (workbench_soc_consistency_browser.cjs) not run here")
        r = subprocess.run([node, "tests/soc_consistency.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "soc_consistency ok"), r.stderr)

    def test_at05_profile_or_snapshot_change_not_current_pass(self):
        self.assertEqual(run(contract())[0]["verdict"], "PASS")
        for x in (ctx(snap="S0"), ctx(prof="P2")):
            r, f = run(contract(), x)
            self.assertNotEqual(r["verdict"], "PASS")
            self.assertIn("evid.stale", f)
        c = contract(); c["profileRef"] = "P2"
        for b in c["ipBindings"]:
            b["profileRef"] = "P2"
        self.assertNotEqual(run(c)[0]["verdict"], "PASS")  # evidence recorded under P1

    def test_d01_width_mismatch_both_ips_legal_alone(self):
        self.assertEqual(run(contract())[0]["verdict"], "PASS")
        c = contract(); c["connectionRefs"][0]["to"]["width"] = 16
        r, f = run(c)
        self.assertEqual(r["verdict"], "FAIL")
        self.assertEqual(f["conn.width_mismatch"]["affectedRefs"], ["c1", "u_a", "u_b"])
        x = dict(ctx(), localResults={"u_a": "PASS", "u_b": "PASS"})
        self.assertEqual(run(c, x)[0]["verdict"], "FAIL")

    def test_d02_address_overlap(self):
        c = contract(); c["addressSpaceRefs"][1]["base"] = 0x400
        r, f = run(c)
        self.assertEqual(r["verdict"], "FAIL")
        self.assertIn("[0x400,0x1000)", f["addr.overlap"]["detail"])
        c["addressSpaceRefs"][1]["base"] = 0x1000
        self.assertEqual(run(c)[0]["verdict"], "PASS")

    def test_d03_reset_order_conflict(self):
        c = contract(); c["domainRefs"][0]["after"] = ["r_b"]
        r, f = run(c)
        self.assertEqual(r["verdict"], "FAIL")
        self.assertEqual(set(f["dom.reset_order_conflict"]["affectedRefs"]), {"r_a", "r_b", "u_a", "u_b"})
        c["domainRefs"][0]["after"] = []
        self.assertEqual(run(c)[0]["verdict"], "PASS")

    def test_d04_missing_ip_partial(self):
        c = contract(); c["ipBindings"][1]["available"] = False
        r, f = run(c)
        self.assertEqual((r["verdict"], r["partialInstances"]), ("PARTIAL", ["u_b"]))
        self.assertEqual(f["ip.unavailable"]["classification"], "partial")
        c = contract(); c["ipBindings"][1]["definitionRef"] = None
        self.assertEqual(run(c)[0]["verdict"], "PARTIAL")

    def test_d05_ip_revision_makes_dependent_evidence_stale(self):
        c = contract()
        self.assertEqual(sc.analyze(c, ctx())["verdict"], "PASS")
        r = sc.reevaluate(c, ctx(), {"u_a"})
        self.assertNotEqual(r["verdict"], "PASS")
        self.assertIn("evid.stale", {f["ruleId"] for f in r["findings"]})
        self.assertTrue({"u_a", "c1", "as_a"} <= set(r["staleRefs"]))
        r2 = sc.reevaluate(c, ctx(), {"u_b"})  # evidence depends only on u_a
        self.assertNotIn("evid.stale", {f["ruleId"] for f in r2["findings"]})

    def test_fixture_cases_registered(self):
        d = json.loads((ROOT / "tests/contracts/hardware-domain-detail-part2.json").read_text(encoding="utf8"))
        ids = {x["id"] for x in d["cases"]}
        self.assertTrue({f"SOC-D0{i}" for i in range(1, 6)} <= ids)


if __name__ == "__main__":
    unittest.main()
