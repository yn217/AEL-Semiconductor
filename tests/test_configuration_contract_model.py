import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader

BASE = dict(schemaVersion=1, revision=1, lifecycle="draft", profileId="default",
            baseSnapshotId="S1", instancePath=["top"], sourceAnchorRefs=["A-1"])
VALUE = dict(type="integer", value="1")


def parameter(id="P-DEPTH", **extra):
    return dict(BASE, id=id, kind="Parameter", name="DEPTH", typeRef="T-INT",
                legalDomain=dict(type="integerRange", minimum="1", maximum=None),
                defaultValue=VALUE, dependencyRefs=[], derivedExprRef=None,
                sourceAnchors=["A-1"], **extra)


def profile(**extra):
    return dict(BASE, id="CP-1", kind="ConfigurationProfile",
                parameterBindings=[dict(parameterRef="P-DEPTH", value=VALUE)],
                compileProfileRef=None, applicability="unknown", approvalRef=None, **extra)


def result():
    return dict(BASE, id="VR-1", kind="VariantResult", legalStatus="unknown",
                elaborationRef=None, obligationRefs=[], evidenceRefs=[])


def constraint():
    return dict(BASE, id="VC-1", kind="VariantConstraint", predicateRef="E-1", reason="DEPTH>=1")


class ConfigurationContractTest(unittest.TestCase):
    def test_duplicate_profile_bindings_do_not_choose_a_winner(self):
        pr = profile()
        pr["parameterBindings"].append(dict(parameterRef="P-DEPTH", value=dict(type="integer", value="2")))
        self.assertIn("duplicate-binding", [e["rule"] for e in model_loader.check_configuration_records([parameter(), pr])])

    def test_valid_records(self):
        self.assertEqual(model_loader.check_configuration_records(
            [parameter(), profile(), result(), constraint()]), [])

    def test_unknown_is_representable_and_distinct_from_zero(self):
        p = parameter()
        p["legalDomain"] = dict(type="unknown")
        p["defaultValue"] = dict(type="unknown")
        self.assertEqual(model_loader.check_configuration_records([p]), [])
        p["defaultValue"] = dict(type="integer", value="0")
        self.assertEqual(model_loader.check_configuration_records([p]), [])
        self.assertNotEqual(dict(type="unknown"), p["defaultValue"])

    def test_missing_and_extra_fields(self):
        for field in ("typeRef", "legalDomain", "defaultValue", "dependencyRefs", "derivedExprRef", "sourceAnchors"):
            p = parameter()
            del p[field]
            self.assertEqual(model_loader.check_configuration_records([p])[0]["rule"], "schema", field)
        self.assertEqual(model_loader.check_configuration_records([parameter(extra=1)])[0]["rule"], "schema")
        for field in ("baseSnapshotId", "profileId", "instancePath"):
            r = result()
            del r[field]
            self.assertEqual(model_loader.check_configuration_records([r])[0]["rule"], "schema", field)

    def test_invalid_values(self):
        r = result()
        r["legalStatus"] = "maybe"
        p = parameter()
        p["defaultValue"] = dict(type="integer", value="01")
        pr = profile()
        pr["applicability"] = "skipped"
        c = constraint()
        c["reason"] = ""
        for record in (r, p, pr, c, dict(kind="Other")):
            self.assertEqual(len(model_loader.check_configuration_records([record])), 1)

    def test_duplicate_and_unresolved(self):
        self.assertEqual(model_loader.check_configuration_records([parameter(), parameter()])[0]["rule"], "duplicate-id")
        self.assertEqual(model_loader.check_configuration_records([profile()])[0]["rule"], "unresolved-ref")
        p = parameter()
        p["dependencyRefs"] = ["P-MISSING"]
        self.assertEqual(model_loader.check_configuration_records([p])[0]["rule"], "unresolved-ref")

    def test_profile_and_snapshot_mismatch(self):
        for key, value in (("baseSnapshotId", "S2"), ("profileId", "other")):
            p = copy.deepcopy(parameter())
            p[key] = value
            errors = model_loader.check_configuration_records([p, profile()])
            self.assertEqual([e["rule"] for e in errors], ["snapshot-profile-mismatch"], key)

    def test_cycle_is_not_decided_here(self):
        a, b = parameter("P-A"), parameter("P-B")
        a["dependencyRefs"], b["dependencyRefs"] = ["P-B"], ["P-A"]
        self.assertEqual(model_loader.check_configuration_records([a, b]), [])


if __name__ == "__main__":
    unittest.main()
