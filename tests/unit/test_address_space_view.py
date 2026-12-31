"""#368 docs/50 9.4 GUI wiring: snapshot-pinned read view, route/OpenAPI/viewer wiring, unknown never a verdict."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import address_space_view as av
from unit.test_address_space_model import SNAP, PROF, region, space, access, translation


def view(records, snap=SNAP, prof=PROF):
    return av.read_view(snap, prof, records)


def priority_pair(p1, p2, **extra):
    return [region("REG-1", "4096", "512", priority=p1, **extra),
            region("REG-2", "4352", "512", priority=p2)]


class ReadView(unittest.TestCase):
    def test_normal_region_overlap_and_access_rows(self):
        regs = priority_pair(2, 1)
        v = view([space(["REG-1", "REG-2"])] + regs + [access(address="8192")])
        self.assertEqual(v["status"], "ok")
        s = v["spaces"][0]
        self.assertEqual([r["id"] for r in s["regions"]], ["REG-1", "REG-2"])
        self.assertEqual(s["regions"][0]["sourceAnchorRefs"], ["ANC-ADDR"])
        self.assertEqual(s["overlaps"][0]["decodeWinner"], "REG-1")
        self.assertEqual(s["accesses"][0]["result"], "decode_miss")

    def test_access_hit_carries_region_anchor_for_jump(self):
        v = view([space(["REG-1"]), region("REG-1", "4096", "512", priority=1, decodeCondition="address_range"), access(address="4200")])
        a = v["spaces"][0]["accesses"][0]
        self.assertEqual((a["result"], a["regions"], a["sourceAnchorRefs"]), ("hit", ["REG-1"], ["ANC-ADDR"]))

    def test_decode_miss_keeps_access_specification_anchor(self):
        probe = access(address="8192", sourceAnchorRefs=["ANC-ERROR"])
        a = view([space(["REG-1"]), region("REG-1", "4096", "512"), probe])["spaces"][0]["accesses"][0]
        self.assertEqual(a["result"], "decode_miss")
        self.assertEqual(a["sourceAnchorRefs"], ["ANC-ERROR"])

    def test_unknown_decode_or_missing_region_does_not_become_a_hit_or_miss(self):
        v = view([space(['REG-1']), region('REG-1', '4096', '512'), access(address='4200')])
        self.assertEqual(v['spaces'][0]['accesses'][0]['result'], 'unknown')
        v = view([space(['REG-1']), access(address='4200')])
        self.assertEqual(v['spaces'][0]['status'], 'unknown')
        self.assertEqual(v['spaces'][0]['accesses'][0]['result'], 'unknown')

    def test_decode_and_error_spec_anchors_are_not_invented(self):
        v = view([space(["REG-1"]), region("REG-1", "4096", "512")])
        r = v["spaces"][0]["regions"][0]
        self.assertIsNone(r["decodeAnchor"])
        self.assertIsNone(r["errorSpecAnchor"])

    def test_unstated_priority_is_unknown_not_a_winner(self):
        v = view([space(["REG-1", "REG-2"])] + priority_pair({"state": "unknown"}, {"state": "unknown"}))
        self.assertEqual(v["spaces"][0]["overlaps"][0]["decodeWinner"], "unknown")

    def test_equal_priority_is_unknown_winner(self):
        v = view([space(["REG-1", "REG-2"])] + priority_pair(3, 3))
        self.assertEqual(v["spaces"][0]["overlaps"][0]["decodeWinner"], "unknown")

    def test_alias_without_stated_mode_is_unknown_verdict(self):
        regs = priority_pair(2, 1, aliasRef="REG-2")
        v = view([space(["REG-1", "REG-2"])] + regs)
        o = v["spaces"][0]["overlaps"][0]
        self.assertEqual((o["kind"], o["aliasVerdict"]), ("alias", "unknown"))

    def test_word_unit_is_unknown_and_has_no_regions(self):
        v = view([space(["REG-1"], unit="word"), region("REG-1", "4096", "512"), access()])
        s = v["spaces"][0]
        self.assertEqual((s["status"], s["regions"], s["overlaps"]), ("unknown", [], []))
        self.assertEqual(s["accesses"][0]["result"], "unknown")

    def test_undetermined_burst_is_unknown(self):
        v = view([space(["REG-1"]), region("REG-1", "4096", "512", priority=1),
                  access(address="4200", burstKind={"state": "unknown"})])
        self.assertEqual(v["spaces"][0]["accesses"][0]["result"], "unknown")

    def test_not_applicable_is_kept_apart_from_undetermined(self):
        for state, text in (("unknown", "undetermined"), ("notApplicable", "notApplicable")):
            v = view([space(["REG-1"]), region("REG-1", "4096", "512", priority=1, permissions={"state": state}),
                      access(address="4200")])
            a = v["spaces"][0]["accesses"][0]
            self.assertEqual(a["result"], "unknown")
            self.assertIn(text, a["reason"])
            v = view([space(["REG-1"]), region("REG-1", "4096", "512", priority=1),
                      access(address="4200", burstKind={"state": state})])
            a = v["spaces"][0]["accesses"][0]
            self.assertEqual(a["result"], "unknown")
            self.assertIn(text, a["reason"])

    def test_access_is_unknown_when_space_is_ambiguous(self):
        other = dict(space(["REG-1"]), id="SPACE-B")
        v = view([space(["REG-1"]), other, region("REG-1", "4096", "512", priority=1), access(address="4200")])
        for s in v["spaces"]:
            self.assertEqual(s["accesses"][0]["result"], "unknown")

    def test_boundary_end_exceeds_address_bits_is_invalid(self):
        v = view([space(["REG-1"], bits=8), region("REG-1", "200", "100")])
        r = v["spaces"][0]["regions"][0]
        self.assertEqual(r["status"], "invalid")

    def test_other_snapshot_or_profile_is_reported_not_judged(self):
        recs = [space(["REG-1"]), region("REG-1", "4096", "512")]
        v = view(recs, snap="SNAP-2")
        self.assertEqual((v["status"], v["spaces"]), ("unknown", []))
        self.assertIn("stale-snapshot", [f["code"] for f in v["findings"]])
        v = view(recs, prof="gate")
        self.assertEqual(v["status"], "unknown")
        self.assertIn("profile-mismatch", [f["code"] for f in v["findings"]])

    def test_empty_and_unusable_records_are_unknown(self):
        self.assertEqual(view([])["status"], "unknown")
        self.assertEqual(view([None, {"kind": "Region"}, "x"])["status"], "unknown")

    def test_schema_invalid_record_is_a_finding(self):
        v = view([space(["REG-1"]), region("REG-1", "-1", "512"), region("REG-9", "0", "1")])
        self.assertIn("schema", [f["code"] for f in v["findings"]])

    def test_view_is_json_serializable(self):
        json.dumps(view([space(["REG-1"]), region("REG-1", "4096", "512"), access()]))


class Wiring(unittest.TestCase):
    def test_openapi_documents_route_served_by_serve(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        self.assertIn("/api/address-space/{snapshot}", spec["paths"])
        self.assertIn("/api/address-space/", (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8"))

    def test_app_wires_viewer_module_which_calls_the_api(self):
        app = (ROOT / "viewer/app/app.js").read_text(encoding="utf-8")
        self.assertIn("features/contracts/address-space.mjs", app)
        self.assertIn("setupAddressSpace", app)
        self.assertIn("sael:source-jump", app)
        mod = (ROOT / "viewer/features/contracts/address-space.mjs").read_text(encoding="utf-8")
        self.assertIn("/api/address-space/", mod)

    def test_node_viewer_test(self):
        r = subprocess.run(["node", str(ROOT / "tests/address_space.test.mjs")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
