"""#384 docs/53 §7/§9.5 acceptance (53-AT-01..05, D2D-D01..05) on isolated in-test fixtures.
Expected values are written from the spec sentences, not copied from implementation output.
Items whose implementation does not exist yet (AT-04 GUI navigation) fail on purpose; nothing is skipped."""
import copy
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import chiplet_contract as cc
import chiplet_view
from chiplet_exploration import AXES, explore

RECOVERY = {e: dict(inflight="replay", creditReinit=True) for e in cc.EVENTS}
RECOVERY["retrain"]["acceptCondition"] = "training done and credit re-initialised"


def good_link():
    return copy.deepcopy(dict(
        endpoints=[dict(width=4, format="FLIT", creditUnit=16, laneMap=[0, 1, 2, 3]),
                   dict(width=4, format="FLIT", creditUnit=16, laneMap=[0, 1, 2, 3])],
        training=[dict(state="TRAIN", acceptAllowed=False), dict(state="ACTIVE", acceptAllowed=True)],
        recovery=RECOVERY, linkActive=True, acceptAllowed=True))


def inject(kind):
    link = good_link()
    if kind == "D2D-D01":
        del link["training"][0]["acceptAllowed"]
    elif kind == "D2D-D02":
        del link["recovery"]["one_side_reset"]["inflight"]
    elif kind == "D2D-D03":
        link["endpoints"][1]["laneMap"] = [1, 0, 2, 3]
    elif kind == "D2D-D04":
        link["endpoints"][1]["creditUnit"] = 8
    elif kind == "D2D-D05":
        del link["recovery"]["retrain"]["acceptCondition"]
    return link


EXPECT = {  # injected fault -> (finding code, overall status), from docs/53 §9.2 / §9.5
    "D2D-D01": ("TRAINING_ACCEPT_UNDEFINED", "unknown"),
    "D2D-D02": ("INFLIGHT_UNDEFINED", "unknown"),
    "D2D-D03": ("LANE_MAP_MISMATCH", "fail"),
    "D2D-D04": ("CREDIT_UNIT_MISMATCH", "fail"),
    "D2D-D05": ("RETRAIN_ACCEPT_CONDITION_UNKNOWN", "unknown"),
}


def codes(link):
    return [f["code"] for f in cc.evaluate_link(link)["findings"]]


def run_node(src):
    node = shutil.which("node")
    if not node:
        raise AssertionError("node is required for the viewer model checks")
    r = subprocess.run([node, "--input-type=module", "-e", src], cwd=ROOT, capture_output=True,
                       text=True, timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr)
    return r.stdout


class PairMixin:
    def pair(self, kind):
        code, status = EXPECT[kind]
        good = cc.evaluate_link(good_link())
        self.assertEqual((good["status"], good["findings"]), ("pass", []))
        bad = cc.evaluate_link(inject(kind))
        self.assertEqual(codes(inject(kind)), [code])
        self.assertEqual(bad["status"], status)
        self.assertEqual(bad["standardConformance"], "not_assessed")


class D2DPairs(PairMixin, unittest.TestCase):
    def test_d2d_d01(self):
        self.pair("D2D-D01")
        self.assertEqual(cc.evaluate_link(inject("D2D-D01"))["findings"][0]["state"], "TRAIN")

    def test_d2d_d02(self):
        self.pair("D2D-D02")
        self.assertEqual(cc.evaluate_link(inject("D2D-D02"))["findings"][0]["event"], "one_side_reset")

    def test_d2d_d03(self):
        self.pair("D2D-D03")
        crossed = good_link()
        for e in crossed["endpoints"]:
            e["laneMap"] = [1, 0, 2, 3]
        self.assertEqual(codes(crossed), [])

    def test_d2d_d04(self):
        self.pair("D2D-D04")
        self.assertEqual(cc.evaluate_link(inject("D2D-D04"))["findings"][0]["values"], [16, 8])

    def test_d2d_d05(self):
        self.pair("D2D-D05")
        self.assertEqual(cc.evaluate_link(inject("D2D-D05"))["findings"][0]["event"], "retrain")


class AT01(unittest.TestCase):
    def test_normal_and_boundary_against_independent_oracle(self):
        self.assertEqual(cc.evaluate_link(good_link())["status"], "pass")
        one = good_link()
        for e in one["endpoints"]:
            e.update(width=1, laneMap=[0])
        self.assertEqual(codes(one), [])
        self.assertEqual(cc.evaluate_link(one)["accept"], "allowed")
        short = good_link()
        short["endpoints"][0]["laneMap"] = [0, 1, 2]
        self.assertEqual(codes(short), ["LANE_MAP_MISMATCH"])
        wide = good_link()
        wide["endpoints"][1].update(width=8, laneMap=list(range(8)))
        self.assertIn("WIDTH_MISMATCH", codes(wide))

    def test_active_and_accept_are_independent(self):
        oracle = {(True, True): "allowed", (True, False): "denied", (False, True): "denied",
                  (False, False): "denied", (True, None): "unknown", (None, True): "unknown"}
        for (active, accept), want in oracle.items():
            link = dict(good_link(), linkActive=active, acceptAllowed=accept)
            self.assertEqual(cc.evaluate_link(link)["accept"], want, (active, accept))


class AT02(unittest.TestCase):
    def test_every_injected_fault_is_detected_with_evidence(self):
        for kind in EXPECT:
            findings = cc.evaluate_link(inject(kind))["findings"]
            self.assertEqual(len(findings), 1, kind)
            f = findings[0]
            self.assertEqual(f["code"], EXPECT[kind][0])
            self.assertTrue(set(f) - {"code", "severity"}, kind + ": finding shows no evidence field")

    def test_clean_link_has_no_false_detection(self):
        self.assertEqual(codes(good_link()), [])


class AT03(unittest.TestCase):
    def test_unknown_zero_and_external_are_distinct(self):
        zero = good_link()
        zero["endpoints"][0]["creditUnit"] = 0
        self.assertEqual(codes(zero), ["CREDIT_UNIT_MISMATCH"])
        missing = good_link()
        del missing["endpoints"][0]["creditUnit"]
        self.assertEqual(codes(missing), ["CREDIT_UNIT_UNKNOWN"])
        self.assertEqual(cc.evaluate_link(missing)["status"], "unknown")
        self.assertEqual(cc.physical_check("ber")["status"], "external")
        with self.assertRaises(ValueError):
            cc.physical_check("anything")

    def test_out_of_scope_needs_reason_and_anchor_and_is_not_unknown(self):
        facts = sorted({f for fs in AXES.values() for f in fs})
        contract = dict(profileId="P", snapshotId="S", links=[dict(id="L", defined=facts)])
        key = "L/power_down_x_wake"

        def state(ex):
            return {r["axis"]: r["state"] for r in explore(contract, [], exclusions=ex)["rows"]}["power_down_x_wake"]

        self.assertEqual(state({key: dict(reason="no power states", sourceAnchorRefs=["A1"])}), "out_of_scope")
        self.assertEqual(state({key: dict(reason="no power states", sourceAnchorRefs=[])}), "unknown")
        self.assertEqual(state({}), "unexplored")
        undefined = dict(contract, links=[dict(id="L", defined=[f for f in facts if f != "wake"], undefined=["wake"])])
        row = {r["axis"]: r["state"] for r in explore(undefined, [])["rows"]}
        self.assertEqual(row["power_down_x_wake"], "unknown")


class AT04(unittest.TestCase):
    def test_ambiguous_evidence_does_not_show_as_a_match(self):
        logs = chiplet_view.compare_logs([dict(id="A", value=1)],
                                         [dict(id="A", value=1), dict(id="A", value=2)])
        self.assertEqual(logs[0]["result"], "unknown")
        state = chiplet_view.link_state(dict(trainingState="TRAIN", active=True),
                                        [dict(state="TRAIN", acceptAllowed=True),
                                         dict(state="TRAIN", acceptAllowed=False)])
        self.assertEqual(state["acceptAllowed"], "unknown")

    def test_gui_integration_and_browser_e2e_exist(self):
        app = (ROOT / "viewer" / "app/app.js").read_text(encoding="utf-8")
        self.assertTrue("chiplet-contract" in app, "viewer/app/app.js does not use the chiplet view (not implemented)")
        self.assertTrue((ROOT / "tests" / "workbench_chiplet_contract_browser.cjs").exists(),
                        "no real-browser E2E for source<->RTL/pattern navigation (not implemented)")

    def test_view_rows_carry_source_and_rtl_anchors(self):
        out = run_node("""
import * as c from './viewer/features/contracts/chiplet-contract.mjs'
const v=c.buildChipletView({snapshot:'s',profile:'p',dies:[{id:'D1'}],links:[{id:'L1',endpoints:[{width:4},{width:4}],
 sourceAnchorRefs:['A1'],rtlAnchorRefs:['R1']}]},{snapshot:'s',profile:'p'})
console.log(JSON.stringify(v.links[0]))""")
        self.assertTrue("A1" in out, "view model drops the spec anchor (not implemented)")
        self.assertTrue("R1" in out, "view model drops the RTL anchor (not implemented)")


class AT05(unittest.TestCase):
    def test_exploration_registration_goes_stale(self):
        facts = sorted({f for fs in AXES.values() for f in fs})
        contract = dict(profileId="P1", snapshotId="S1", links=[dict(id="L", defined=facts)])

        def state(**change):
            entry = dict(profileId="P1", snapshotId="S1", caseRefs=["C"], obligationRefs=["O"])
            entry.update(change)
            reg = {"L/degraded_width": entry}
            return {r["axis"]: r["state"] for r in explore(contract, ["O"], reg)["rows"]}["degraded_width"]

        self.assertEqual(state(), "registered")
        self.assertEqual(state(snapshotId="S0"), "unexplored")
        self.assertEqual(state(profileId="P0"), "unexplored")

    def test_viewer_evidence_is_not_current_after_pin_change(self):
        out = json.loads(run_node("""
import * as c from './viewer/features/contracts/chiplet-contract.mjs'
const logs=[{id:1,snapshot:'s1',profile:'p'}]
console.log(JSON.stringify([c.currentEvidence(logs,{snapshot:'s1',profile:'p'})[0].current,
 c.currentEvidence(logs,{snapshot:'s2',profile:'p'})[0].current,
 c.currentEvidence(logs,{snapshot:'s1',profile:'q'})[0].current,
 c.pinCheck({snapshot:'s1',profile:'p'},{snapshot:'s2',profile:'p'}).stale]))"""))
        self.assertEqual(out, [True, False, False, True])


if __name__ == "__main__":
    unittest.main()
