"""#345 docs/46 §9.1 data types (candidate schema). Fixture values are provisional, not product results."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader as ml

COMMON = dict(snapshotId="SNAP1", profileId="default", instancePath=["top", "mem"],
              sourceAnchorRefs=["ANC-RAS-1"], approval="draft")
PROT = dict(COMMON, id="PROT-1", kind="Protection", protectedRefs=["SIG-DATA"], codeKind="SECDED",
            dataBits=64, checkBits=8, guaranteedDetection=2, guaranteedCorrection=1, layoutRef="unknown")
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
        self.assertEqual(codes([mod(PROT, snapshotId="OLD"), FAULT]), ["RAS-STALE", "RAS-REF"])
        self.assertEqual(codes([PROT], profile="other"), ["RAS-STALE"])

    def test_id_instance_and_approval(self):
        self.assertEqual(codes([mod(PROT, id="prot-1")]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(PROT, instancePath=[])]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(PROT, approval="auto")]), ["RAS-SCHEMA"])
        self.assertEqual(codes([mod(PROT, kind="Recovery")]), ["RAS-SCHEMA"])


if __name__ == "__main__":
    unittest.main()
