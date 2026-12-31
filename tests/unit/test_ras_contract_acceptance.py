"""46-AT and RAS-D acceptance on an isolated, provisional SECDED fixture."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ras_contract as ras
import ras_view_model as view

S, P = "a" * 64, "rtl"
PROTECTION = dict(id="PROT", dataBits=8, checkBits=5, guaranteedCorrection=1,
                  guaranteedDetection=2, protectedRefs=["DATA"], codeKind="SECDED")
BASE = dict(id="FI", targetRef="PROT", point="after_store", snapshotId=S, profileId=P)


class RasAcceptance(unittest.TestCase):
    def test_46_at_01_and_d01_d02_d03(self):
        # Independent expectations from docs/46 §9.5, including both width boundaries.
        for bits, expected in (([], "no_error"), ([0], "corrected"), ([12], "corrected"),
                               ([0, 12], "detected_uncorrectable"),
                               ([0, 1, 12], "outside_guarantee")):
            with self.subTest(bits=bits):
                result = ras.evaluate_case(PROTECTION, dict(BASE, bitPositions=bits))
                self.assertEqual(result["guarantee"], expected)
                if len(bits) == 3:
                    self.assertEqual(result["verdict"], "unknown")

    def test_46_at_02_and_d05(self):
        good = ras.evaluate_case(PROTECTION, dict(BASE, bitPositions=[0]), observe_point="after_store")
        bad = ras.evaluate_case(PROTECTION, dict(BASE, bitPositions=[0]), observe_point="before_store")
        self.assertNotIn("INJECTION_OBSERVATION_MISMATCH", [f["code"] for f in good["findings"]])
        self.assertIn("INJECTION_OBSERVATION_MISMATCH", [f["code"] for f in bad["findings"]])
        self.assertEqual(bad["verdict"], "fail")

    def test_46_at_03_and_d04(self):
        self.assertEqual(ras.scrub_write_priority(None), dict(status="undefined", winner=None))
        self.assertEqual(ras.scrub_write_priority("write")["winner"], "write")
        unknown = ras.evaluate_case(dict(PROTECTION, guaranteedCorrection=None), dict(BASE, bitPositions=[0]))
        self.assertEqual(unknown["guarantee"], "unknown")
        records = [dict(id="FI", kind="FaultInjection", outOfScope=True, outOfScopeReason="excluded",
                        sourceAnchorRefs=["ANC"])]
        excluded = view.read_view(S, P, records)["injections"][0]
        self.assertEqual(excluded["applicability"], "not_applicable")

    def test_46_at_05(self):
        injection = dict(targetRef="PROT", bitPositions=[0], snapshot=S, profile=P)
        for observed in (dict(snapshot="old", profile=P), dict(snapshot=S, profile="other"),
                         dict(profile=P)):
            with self.subTest(observed=observed):
                result = ras.compare_run(PROTECTION, injection, dict(correctedValue=7),
                                         dict(observed, correctedValue=7), snapshot=S, profile=P)
                self.assertTrue(all(row["status"] == "unknown" for row in result["rows"]))

    def test_46_at_04_source_reference_preserved_and_stale_blocked(self):
        common = dict(snapshotId=S, profileId=P, instancePath=["top"], sourceAnchorRefs=["ANC"])
        protection = dict(common, **PROTECTION, kind="Protection")
        fault = dict(common, id="FI", kind="FaultInjection", targetRef="PROT", bitPositions=[0])
        current = view.read_view(S, P, [protection, fault])["injections"][0]
        self.assertEqual((current["id"], current["anchorRef"]), ("FI", "ANC"))
        old = view.read_view(S, P, [protection, dict(fault, snapshotId="old")])["injections"][0]
        self.assertTrue(old["stale"])


if __name__ == "__main__":
    unittest.main()
