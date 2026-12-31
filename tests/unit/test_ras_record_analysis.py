import unittest

from test_ras_contract_model import PROT, FAULT, ERR, mod
from sael.core.ras_contract import ASPECTS
from sael.core.ras_record_analysis import analyze_ras_records
from sael.core.ras_contract import check_injection_case

SCOPE = dict(snapshotId="SNAP1", profileId="default", instancePath=["top", "mem"], sourceAnchorRefs=["ANC-RAS-1"])
REFS = {field: [dict(id=rid, kind=kind, snapshotId="SNAP1", profileId="default",
                     instancePath=["top", "mem"], sourceAnchorRefs=["ANC-RAS-1"])]
        for field, rid, kind in (("protectedRefs", "SIG-DATA", "Signal"), ("eventRef", "EV-1", "FaultEvent"))}


def analyze(**kw):
    args = dict(snapshot="SNAP1", profile="default", anchor_ids={"ANC-RAS-1"}, references=REFS,
                context=dict(SCOPE, point="after_store"))
    args.update(kw)
    return analyze_ras_records([PROT, FAULT], "PROT-1", "FI-1", **args)


class RasRecordAnalysisTest(unittest.TestCase):
    def test_layout_counts_must_match_declared_data_and_check_widths(self):
        protection = dict(id="P", dataBits=2, checkBits=1, layoutRef="L")
        injection = dict(targetRef="P", point="after_store", bitPositions=[2])
        self.assertEqual(check_injection_case(protection, injection, ["data", "data", "check"])[2], ["check"])
        findings, _, kinds = check_injection_case(protection, injection, ["data", "check", "check"])
        self.assertEqual(kinds, "unknown")
        self.assertIn("LAYOUT_WIDTH_MISMATCH", [f["code"] for f in findings])

    def test_explicit_aspects_are_compared_independently(self):
        aspects = {name: "expected" for name in ASPECTS}
        observed = dict(SCOPE, **aspects)
        observed["irq"] = "different"
        result = analyze(expectations=dict(SCOPE, aspects=aspects), observed=observed)
        self.assertEqual(result["weight"], 1)
        self.assertEqual(result["aspects"]["irq"]["status"], "mismatch")
        self.assertEqual(result["aspects"]["poison"]["status"], "match")
        self.assertEqual(result["verdict"], "fail")

    def test_unsourced_context_and_foreign_expectations_are_unknown(self):
        self.assertEqual(analyze(context=dict(SCOPE, snapshotId="old", point="after_store"))["verdict"], "unknown")
        self.assertEqual(analyze(expectations=dict(SCOPE, profileId="other", aspects={})) ["verdict"], "unknown")
        self.assertEqual(analyze(references={})["verdict"], "unknown")
        self.assertEqual(analyze(context=dict(SCOPE, instancePath=["other"], point="after_store"))["verdict"], "unknown")

    def test_outside_guarantee_and_stale_observation_do_not_pass(self):
        injection = mod(FAULT, bitPositions=[1, 2, 3])
        aspects = {name: "expected" for name in ASPECTS}
        result = analyze_ras_records([PROT, injection], "PROT-1", "FI-1", snapshot="SNAP1", profile="default",
            anchor_ids={"ANC-RAS-1"}, references=REFS, context=dict(SCOPE, point="after_store"),
            expectations=dict(SCOPE, aspects=aspects), observed=dict(SCOPE, **aspects))
        self.assertEqual(result["scope"], "outside_guarantee")
        self.assertEqual(result["verdict"], "unknown")
        result = analyze(expectations=dict(SCOPE, aspects=aspects), observed=dict(SCOPE, snapshotId="old", **aspects))
        self.assertTrue(all(r["status"] == "unknown" for r in result["aspects"].values()))

    def test_unrecognized_syndrome_class_cannot_pass(self):
        aspects = {name: "expected" for name in ASPECTS}
        result = analyze_ras_records([PROT, FAULT, ERR], "PROT-1", "FI-1", snapshot="SNAP1", profile="default",
            anchor_ids={"ANC-RAS-1"}, references=REFS, context=dict(SCOPE, point="after_store"),
            expectations=dict(SCOPE, aspects=aspects), observed=dict(SCOPE, **aspects))
        self.assertEqual(result["verdict"], "unknown")


if __name__ == "__main__":
    unittest.main()
