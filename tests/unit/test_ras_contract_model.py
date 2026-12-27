"""#345 docs/46 §9.1 data types (candidate schema). Fixture values are provisional, not product results."""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import model_loader as ml

COMMON = dict(snapshotId="SNAP1", profileId="default", instancePath=["top", "mem"],
              sourceAnchorRefs=["ANC-RAS-1"], approval="draft")
PROT = dict(COMMON, id="PROT-1", kind="Protection", protectedRefs=["SIG-DATA"], codeKind="SECDED",
            dataBits=64, checkBits=8, guaranteedDetection=2, guaranteedCorrection=1, layoutRef="unknown",
            undetectableRange={"state": "unknown"}, scrub={"state": "unknown"})
FAULT = dict(COMMON, id="FI-1", kind="FaultInjection", targetRef="PROT-1", bitPositions=[3],
             eventRef="EV-1", injectionKind="flip", seed=7)
RULE = {"state": "unknown"}
ERR = dict(COMMON, id="EC-1", kind="ErrorClass", syndromeClass="single", classification="correctable",
           correctionRule={"state": "defined", "text": "flip the bit"}, poisonPolicy=RULE,
           notificationRule={"state": "notApplicable"}, recoveryRule={"state": "undetermined"})


def codes(records, snap="SNAP1", profile="default"):
    return [f["code"] for f in ml.check_ras_records(records, snap, profile)]


def mod(base, **kw):
    r = copy.deepcopy(base)
    r.update(kw)
    return r


class RasContract(unittest.TestCase):
    def test_conflicting_syndrome_classification_is_reported(self):
        other = mod(ERR, id='EC-2', classification='uncorrectable')
        self.assertEqual(codes([PROT, ERR, other]), ['RAS-SYNDROME-CONFLICT'])
        other['instancePath'] = ['top', 'other']
        self.assertEqual(codes([PROT, ERR, other]), [])

    def test_valid_records(self):
        self.assertEqual(codes([PROT, FAULT, ERR]), [])

    def test_unknown_is_accepted_and_distinct_from_zero(self):
        self.assertEqual(codes([mod(PROT, guaranteedCorrection="unknown", guaranteedDetection="unknown")]), [])
        self.assertEqual(codes([mod(PROT, guaranteedCorrection=0)]), [])
        self.assertEqual(codes([mod(PROT, guaranteedCorrection=None)]), ["RAS-SCHEMA"])

    def test_missing_field_and_extra_field_rejected(self):
        p = copy.deepcopy(PROT); del p["checkBits"]
        self.assertEqual(codes([p]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(ERR, extra=1)]), ["RAS-SCHEMA"])
        e = copy.deepcopy(ERR); del e["sourceAnchorRefs"]
        self.assertEqual(codes([e]), ["RAS-SCHEMA"])

    def test_rule_states(self):
        self.assertEqual(codes([mod(ERR, poisonPolicy={"state": "defined"})]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(ERR, poisonPolicy={"state": "guess"})]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(ERR, poisonPolicy={"state": "unknown", "text": "x"})]), ["RAS-SCHEMA"])

    def test_boundaries(self):
        self.assertEqual(codes([mod(PROT, dataBits=0)]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(PROT, checkBits=-1)]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(FAULT, bitPositions=[])]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(FAULT, bitPositions=[1, 1])]), ["RAS-SCHEMA"])
        self.assertEqual(codes([PROT, mod(FAULT, bitPositions=[71])]), [])
        self.assertEqual(codes([PROT, mod(FAULT, bitPositions=[72])]), ["RAS-BIT-RANGE"])

    def test_guarantee_consistency(self):
        self.assertEqual(codes([mod(PROT, guaranteedCorrection=3, guaranteedDetection=2)]), ["RAS-GUARANTEE-ORDER"])
        self.assertEqual(codes([mod(PROT, guaranteedDetection=73)]), ["RAS-GUARANTEE-RANGE"])
        self.assertEqual(codes([mod(PROT, guaranteedCorrection=3, guaranteedDetection="unknown")]), [])

    def test_references(self):
        self.assertEqual(codes([FAULT]), ["RAS-REF"])
        self.assertEqual(codes([ERR, mod(FAULT, targetRef="EC-1")]), ["RAS-REF-KIND"])
        self.assertEqual(codes([PROT, PROT]), ["RAS-DUPLICATE-ID"])

    def test_snapshot_and_profile_mismatch_is_stale_and_not_resolved(self):
        self.assertEqual(codes([mod(PROT, snapshotId="OLD"), FAULT]), ["RAS-STALE", "RAS-STALE"])
        self.assertEqual(codes([mod(PROT, snapshotId="OLD"), mod(FAULT, targetRef="PROT-X")]), ["RAS-STALE", "RAS-REF"])
        self.assertEqual(codes([PROT, FAULT]), [])
        self.assertEqual(codes([PROT], profile="other"), ["RAS-STALE"])

    def test_source_anchor_resolution_when_anchor_set_is_given(self):
        self.assertEqual([f["code"] for f in ml.check_ras_records([PROT], "SNAP1", "default", anchor_ids={"ANC-RAS-1"})], [])
        self.assertEqual([f["code"] for f in ml.check_ras_records([PROT], "SNAP1", "default", anchor_ids={"ANC-OTHER"})],
                         ["RAS-ANCHOR-MISSING"])
        self.assertEqual(codes([PROT]), [])

    def test_id_instance_and_approval(self):
        self.assertEqual(codes([mod(PROT, id="prot-1")]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(PROT, instancePath=[])]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(PROT, approval="auto")]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(PROT, kind="Recovery")]), ["RAS-SCHEMA"])

    def test_detection_gap_and_scrub_must_be_explicit(self):
        self.assertEqual(codes([mod(PROT, scrub={"state": "defined", "text": "scrub on read"})]), [])
        self.assertEqual(codes([{k: v for k, v in PROT.items() if k != "undetectableRange"}]), ["RAS-SCHEMA"])


class CommonFieldsAlignWithRecordSchema(unittest.TestCase):
    """docs/89 §8.2 + docs/19: common fields of the candidate must match schemas/record.schema.json."""

    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[2] / "contracts" / "schemas"
        cls.rec = json.loads((root / "record.schema.json").read_text(encoding="utf-8"))
        cls.cand = json.loads((root / "ras-contract-candidate.schema.json").read_text(encoding="utf-8"))

    def rec_def(self, name):
        return self.rec["$defs"][name]

    def cand_props(self, kind):
        return self.cand["$defs"][kind]["properties"]

    def test_id_and_profile_patterns_equal_record_schema(self):
        self.assertEqual(self.cand["$defs"]["id"]["pattern"], self.rec_def("id")["pattern"])
        self.assertEqual(self.cand_props("protection")["profileId"]["pattern"], self.rec_def("profile")["pattern"])

    def test_instance_path_and_anchor_items_align(self):
        for kind in ("protection", "faultInjection", "errorClass"):
            p = self.cand_props(kind)
            self.assertEqual(p["instancePath"]["minItems"], 1)
            self.assertEqual(p["instancePath"]["items"], {"$ref": "#/$defs/name"})
            self.assertEqual(self.cand["$defs"]["name"], {"type": "string", "minLength": 1})
            self.assertEqual(p["sourceAnchorRefs"], {"$ref": "#/$defs/idList"})
            self.assertEqual(p["snapshotId"], {"$ref": "#/$defs/name"})
        il = self.cand["$defs"]["idList"]
        self.assertEqual(il["items"], {"$ref": "#/$defs/id"})
        self.assertTrue(il["uniqueItems"])

    def test_anchor_refs_are_stricter_than_record_minimum(self):
        # docs/19:59 requires >=1 anchor for fine-grained relations; record schema allows 0 for some kinds.
        self.assertEqual(self.cand["$defs"]["idList"]["minItems"], 1)
        self.assertEqual(codes([mod(PROT, sourceAnchorRefs=[])]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(PROT, sourceAnchorRefs=["ANC-1", "ANC-1"])]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(PROT, sourceAnchorRefs=["anc-1"])]), ["RAS-SCHEMA"])

    def test_id_format_boundaries(self):
        for bad in ("", "1A", "A B", "a", "-A"):
            self.assertEqual(codes([mod(PROT, id=bad)]), ["RAS-SCHEMA"], bad)
        for ok in ("A", "A0_-"):
            self.assertEqual(codes([mod(PROT, id=ok)]), [], ok)

    def test_profile_format_and_blank_snapshot(self):
        self.assertEqual(codes([mod(PROT, profileId="a b")]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(PROT, snapshotId="")]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(PROT, instancePath=["top", ""])]), ["RAS-SCHEMA"])

    def test_no_approval_means_not_parser_output(self):
        # docs/89:41 parser output carries no approval flag; candidate records are structured intent and must carry one.
        p = copy.deepcopy(PROT); del p["approval"]
        self.assertEqual(codes([p]), ["RAS-SCHEMA"])


if __name__ == "__main__":
    unittest.main()
