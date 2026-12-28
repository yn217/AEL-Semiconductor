"""#330 docs/43 §9.1: Arbiter / Fairness / GrantRecord candidate types. Fixture is provisional data, not product output."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader

FIXTURE = json.loads((ROOT / "examples/axi_write_arbiter/arbitration-contract.fixture.json").read_text(encoding="utf-8"))


def check(records, snapshot="SNAP-PROVISIONAL", profile="default"):
    return model_loader.check_arbitration_contract(records, snapshot_id=snapshot, profile=profile)


def codes(result):
    return [f["code"] for f in result["findings"]]


def fixture():
    return copy.deepcopy(FIXTURE)


class ArbitrationContract(unittest.TestCase):
    def test_fixture_is_accepted_and_unknowns_are_reported_not_filled(self):
        result = check(fixture())
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["accepted"], ["ARB-AWA-AW", "FAIR-AWA-001", "GR-AWA-001"])
        pairs = {(u["id"], u["field"], u["state"]) for u in result["unresolved"]}
        self.assertIn(("ARB-AWA-AW", "grantRepresentation", "unknown"), pairs)
        self.assertIn(("FAIR-AWA-001", "bound", "unknown"), pairs)
        self.assertIn(("GR-AWA-001", "pointerPost", "unjudged"), pairs)

    def test_missing_required_field_is_a_schema_finding(self):
        records = fixture()
        del records[0]["lockRule"]
        self.assertEqual(codes(check(records)), ["SCHEMA", "REQUESTER_UNKNOWN"])

    def test_specified_state_without_value_and_zero_for_unknown_are_rejected(self):
        records = fixture()
        records[2]["pointerPost"] = {"state": "specified"}
        records[1]["bound"] = {"state": "specified", "value": "0"}
        self.assertEqual(codes(check(records)), ["SCHEMA", "SCHEMA", "FAIRNESS_REF_MISSING"])

    def test_unknown_state_cannot_carry_a_value(self):
        records = fixture()
        records[2]["pointerPre"] = {"state": "unknown", "value": 0}
        self.assertEqual(codes(check(records)), ["SCHEMA"])

    def test_snapshot_and_profile_mismatch_exclude_the_record(self):
        result = check(fixture(), snapshot="SNAP-OTHER")
        self.assertEqual(codes(result), ["SNAPSHOT_MISMATCH"] * 3)
        self.assertEqual(result["accepted"], [])
        result = check(fixture(), profile="other")
        self.assertEqual(codes(result), ["PROFILE_MISMATCH"] * 3)

    def test_dangling_fairness_ref(self):
        result = check(fixture()[:1] + fixture()[2:])
        self.assertEqual(codes(result), ["FAIRNESS_REF_MISSING"])

    def test_grant_present_and_accept_must_not_be_conflated(self):
        records = fixture()
        records[2]["acceptEvent"] = copy.deepcopy(records[2]["presentEvent"])
        records[0]["acceptEvent"] = copy.deepcopy(records[0]["grantEvent"])
        self.assertEqual(codes(check(records)), ["GRANT_ACCEPT_CONFLATED"] * 2)

    def test_unknown_requester_lock_owner_and_pointer_range(self):
        records = fixture()
        records[2]["requesterRef"] = "REQ-GHOST"
        records[2]["lockOwner"] = {"state": "specified", "value": "REQ-GHOST"}
        records[2]["pointerPre"] = {"state": "specified", "value": 2}
        self.assertEqual(codes(check(records)), ["REQUESTER_UNKNOWN", "LOCK_OWNER_UNKNOWN", "POINTER_OUT_OF_RANGE"])
        records[2]["pointerPre"] = {"state": "specified", "value": 1}
        self.assertNotIn("POINTER_OUT_OF_RANGE", codes(check(records)))

    def test_fairness_bound_requires_assumptions_and_unit(self):
        records = fixture()
        records[1]["bound"] = {"state": "specified", "value": "8"}
        records[1]["assumptions"] = []
        self.assertEqual(codes(check(records)), ["FAIRNESS_ASSUMPTIONS_MISSING", "FAIRNESS_UNIT_MISSING"])
        records[1]["assumptions"] = ["continuous request"]
        records[1]["unit"] = {"state": "specified", "value": "transaction"}
        self.assertEqual(check(records)["findings"], [])

    def test_grant_record_in_another_instance_does_not_borrow_requesters(self):
        records = fixture()
        records[2]["instancePath"] = ["other_arbiter"]
        self.assertEqual(codes(check(records)), ["REQUESTER_UNKNOWN"])

    def test_duplicate_id_and_non_object_input(self):
        records = fixture()
        records.append(copy.deepcopy(records[1]))
        self.assertEqual(codes(check(records)), ["DUPLICATE_ID", "FAIRNESS_REF_MISSING"])
        self.assertEqual(codes(check(["x"])), ["SCHEMA"])

    def test_duplicate_id_records_are_removed_from_accepted(self):
        records = fixture()
        records.append(copy.deepcopy(records[1]))
        result = check(records)
        self.assertEqual(result["accepted"], ["ARB-AWA-AW", "GR-AWA-001"])
        self.assertNotIn("FAIR-AWA-001", {u["id"] for u in result["unresolved"]})

    def test_empty_requester_list_is_rejected(self):
        records = fixture()
        records[0]["requesterRefs"] = []
        self.assertEqual(codes(check(records)), ["SCHEMA", "REQUESTER_UNKNOWN"])

    def test_fixture_anchors_exist_in_real_anchor_records(self):
        real = {p.stem for p in (ROOT / "examples/axi_write_arbiter/.sael/anchors").glob("*.json")}
        result = model_loader.check_arbitration_contract(
            fixture(), snapshot_id="SNAP-PROVISIONAL", profile="default",
            anchor_ids=real, instance_paths={("axi_write_arbiter",)})
        self.assertEqual(result["findings"], [])
        self.assertEqual(len(result["accepted"]), 3)
        self.assertNotIn("anchorRef", {u["field"] for u in result["unresolved"]})

    def test_unresolved_anchor_ref_excludes_the_record(self):
        records = fixture()
        records[1]["anchorRef"] = "ANC-SPEC-999"
        result = model_loader.check_arbitration_contract(
            records, snapshot_id="SNAP-PROVISIONAL", profile="default", anchor_ids={"ANC-SPEC-001", "ANC-SPEC-006"})
        self.assertEqual(codes(result), ["ANCHOR_UNRESOLVED", "FAIRNESS_REF_MISSING"])
        self.assertNotIn("FAIR-AWA-001", result["accepted"])

    def test_unknown_instance_path_excludes_the_record(self):
        records = fixture()
        records[2]["instancePath"] = ["axi_write_arbiter", "ghost"]
        result = model_loader.check_arbitration_contract(
            records, snapshot_id="SNAP-PROVISIONAL", profile="default", instance_paths={("axi_write_arbiter",)})
        self.assertEqual(codes(result), ["INSTANCE_UNRESOLVED"])
        self.assertEqual(result["accepted"], ["ARB-AWA-AW", "FAIR-AWA-001"])

    def test_file_loader_runs_the_same_check(self):
        path = ROOT / "examples/axi_write_arbiter/arbitration-contract.fixture.json"
        result = model_loader.load_arbitration_contract(path, snapshot_id="SNAP-PROVISIONAL", profile="default")
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["accepted"], ["ARB-AWA-AW", "FAIR-AWA-001", "GR-AWA-001"])

    def test_file_loader_rejects_duplicate_keys_and_non_array(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            dup = Path(tmp) / "dup.json"
            dup.write_text('[{"id": "A", "id": "B"}]', encoding="utf-8")
            with self.assertRaises(ValueError):
                model_loader.load_arbitration_contract(dup, snapshot_id="S", profile="default")
            obj = Path(tmp) / "obj.json"
            obj.write_text('{"id": "A"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                model_loader.load_arbitration_contract(obj, snapshot_id="S", profile="default")

    def test_file_loader_rejects_oversized_sidecar(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "oversized.json"
            with path.open("wb") as stream:
                stream.truncate(model_loader.SIDECAR_LIMIT + 1)
            with self.assertRaisesRegex(ValueError, "4 MiB"):
                model_loader.load_arbitration_contract(path, snapshot_id="S", profile="default")

    def test_common_provenance_fields_are_optional_and_validated(self):
        records = fixture()
        records[0]["origin"] = {"adapter": "spec-md", "version": "1", "inputDigest": "a" * 64}
        records[0]["quality"] = "partial"
        records[0]["layer"] = "specIntent"
        records[0]["diagnosticRefs"] = ["DIAG-001"]
        self.assertEqual(check(records)["findings"], [])
        records[1]["origin"] = {"adapter": "spec-md", "version": "1", "inputDigest": "ABC"}
        records[2]["quality"] = "good"
        self.assertEqual(codes(check(records)), ["SCHEMA", "SCHEMA", "FAIRNESS_REF_MISSING"])
        records = fixture()
        records[0]["layer"] = "guess"
        records[0]["diagnosticRefs"] = ["diag-1"]
        self.assertEqual(codes(check(records)), ["SCHEMA", "REQUESTER_UNKNOWN"])

    def test_fairness_without_assumptions_is_reported_unjudged(self):
        records = fixture()
        records[1]["assumptions"] = []
        result = check(records)
        self.assertEqual(result["findings"], [])
        self.assertIn(("FAIR-AWA-001", "assumptions", "unjudged"),
                      {(u["id"], u["field"], u["state"]) for u in result["unresolved"]})

    def test_anchor_and_instance_are_unjudged_when_no_reference_data_is_given(self):
        pairs = {(u["id"], u["field"], u["state"]) for u in check(fixture())["unresolved"]}
        self.assertIn(("ARB-AWA-AW", "anchorRef", "unjudged"), pairs)
        self.assertIn(("GR-AWA-001", "instancePath", "unjudged"), pairs)


if __name__ == "__main__":
    unittest.main()
