import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from model_loader import load_chiplet_contract

BASE = {"schemaVersion": 1, "title": "t", "revision": 1, "lifecycle": "draft", "owner": "o",
        "profileId": "P1", "baseSnapshotId": "S1", "sourceAnchorRefs": ["ANC-1"]}
UNK = {"status": "unknown", "reason": "not stated in spec"}


def rec(kind, id, **kw):
    return {**BASE, "kind": kind, "id": id, **kw}


def good():
    return [
        rec("Die", "DIE-A", instanceRefs=["INST-A"], domainRefs=["DOM-A"]),
        rec("Lane", "LANE-0", width={"status": "specified", "value": 1}, status=UNK,
            repairMapping={"status": "notApplicable", "reason": "no spare"}),
        rec("TrainingRule", "TR-1", state="TRAIN", trigger=UNK, next=UNK, acceptAllowed=UNK, recovery=UNK),
        rec("Link", "LINK-1", endpoints=["DIE-A", "DIE-B"], laneRefs=["LANE-0"], payloadFormat=UNK,
            clockRelation=UNK, creditContract=UNK, retryContract=UNK,
            trainingFsmRef={"status": "specified", "value": "TR-1"}),
    ]


def run(records, snapshot="S1", profile="P1"):
    return load_chiplet_contract(records, snapshot=snapshot, profile=profile)


class ChipletContractTest(unittest.TestCase):
    def test_typed_facts_reject_invalid_specified_values(self):
        for index, field, value in ((1, "width", 0), (1, "width", "8"),
                                    (2, "acceptAllowed", 1), (3, "trainingFsmRef", 9)):
            records = good()
            records[index][field] = dict(status="specified", value=value)
            self.assertIn("schema", [p["code"] for p in run(records)[1]])

    def test_valid_records_with_unknown_kept(self):
        accepted, problems = run(good())
        self.assertEqual(problems, [])
        self.assertEqual(len(accepted), 4)
        self.assertEqual(accepted[1]["status"]["status"], "unknown")

    def test_missing_field_rejected(self):
        records = good()
        del records[3]["retryContract"]
        accepted, problems = run(records)
        self.assertEqual([p["code"] for p in problems], ["schema"])
        self.assertNotIn("LINK-1", [r["id"] for r in accepted])

    def test_unknown_must_not_carry_value_or_zero(self):
        records = good()
        records[1]["width"] = {"status": "unknown", "value": 0, "reason": "x"}
        self.assertEqual(run(records)[1][0]["code"], "schema")
        records[1]["width"] = 0
        self.assertEqual(run(records)[1][0]["code"], "schema")

    def test_unknown_requires_reason_and_no_extra_fields(self):
        records = good()
        records[1]["status"] = {"status": "unknown"}
        self.assertEqual(run(records)[1][0]["code"], "schema")
        records = good()
        records[0]["extra"] = 1
        self.assertEqual(run(records)[1][0]["code"], "schema")

    def test_endpoint_count_boundary(self):
        for endpoints in (["DIE-A"], ["DIE-A", "DIE-B", "DIE-C"], ["DIE-A", "DIE-A"]):
            records = good()
            records[3]["endpoints"] = endpoints
            self.assertEqual(run(records)[1][0]["code"], "schema", endpoints)

    def test_anchor_required(self):
        records = good()
        records[0]["sourceAnchorRefs"] = []
        self.assertEqual(run(records)[1][0]["code"], "schema")

    def test_snapshot_or_profile_mismatch_is_stale(self):
        self.assertEqual({p["code"] for p in run(good(), snapshot="S2")[1]}, {"stale"})
        accepted, problems = run(good(), profile="P2")
        self.assertEqual(accepted, [])
        self.assertEqual(len(problems), 4)

    def test_unresolved_refs_reported(self):
        records = good()
        records[3]["laneRefs"] = ["LANE-9"]
        records[3]["trainingFsmRef"] = {"status": "specified", "value": "LANE-0"}
        problems = run(records)[1]
        self.assertEqual([p["code"] for p in problems], ["unresolved", "unresolved"])

    def test_unknown_training_ref_not_flagged(self):
        records = good()
        records[3]["trainingFsmRef"] = UNK
        self.assertEqual(run(records)[1], [])

    def test_duplicate_id(self):
        records = good() + [copy.deepcopy(good()[0])]
        self.assertEqual(run(records)[1][0]["code"], "duplicate")

    def test_kind_mismatch_fields(self):
        records = good()
        records[0]["laneRefs"] = []
        self.assertEqual(run(records)[1][0]["code"], "schema")


if __name__ == "__main__":
    unittest.main()
