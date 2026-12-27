"""#335 docs/44 §9.1 scoped candidate record catalog."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.configuration_record_catalog import configuration_catalog


def records():
    base = dict(schemaVersion=1, revision=1, lifecycle="draft", profileId="P1",
                baseSnapshotId="S1", instancePath=["top"], sourceAnchorRefs=["A-1"])
    parameter = dict(base, id="P-DEPTH", kind="Parameter", name="DEPTH", typeRef="T-INT",
                     legalDomain=dict(type="integerRange", minimum="1", maximum=None),
                     defaultValue=dict(type="integer", value="1"), dependencyRefs=[],
                     derivedExprRef=None, sourceAnchors=["A-1"])
    profile = dict(base, id="CP-1", kind="ConfigurationProfile",
                   parameterBindings=[dict(parameterRef="P-DEPTH", value=dict(type="integer", value="3"))],
                   compileProfileRef=None, applicability="unknown", approvalRef=None)
    constraint = dict(base, id="VC-1", kind="VariantConstraint", predicateRef="E-1", reason="DEPTH >= 1")
    result = dict(base, id="VR-1", kind="VariantResult", legalStatus="unknown",
                  elaborationRef=None, obligationRefs=[], evidenceRefs=[])
    return [parameter, profile, constraint, result]


class ConfigurationCatalogTests(unittest.TestCase):
    def test_all_four_kinds_are_candidates_and_copies(self):
        source = records()
        catalog = configuration_catalog(source, "S1", "P1", anchor_ids=["A-1"])
        self.assertEqual(set(catalog["records"]), {"P-DEPTH", "CP-1", "VC-1", "VR-1"})
        self.assertEqual(set(catalog["provenance"].values()), {"resolved"})
        self.assertEqual(catalog["findings"], [])
        catalog["records"]["P-DEPTH"]["defaultValue"]["value"] = "9"
        self.assertEqual(source[0]["defaultValue"]["value"], "1")
        self.assertEqual(catalog["records"]["VR-1"]["legalStatus"], "unknown")

    def test_unknown_is_distinct_from_zero_and_no_anchor_resolution(self):
        source = records()
        source[0]["defaultValue"] = dict(type="unknown")
        catalog = configuration_catalog(source, "S1", "P1")
        self.assertEqual(catalog["records"]["P-DEPTH"]["defaultValue"], dict(type="unknown"))
        self.assertEqual(catalog["provenance"]["P-DEPTH"], "unknown")
        source[0]["defaultValue"] = dict(type="integer", value="0")
        self.assertEqual(configuration_catalog(source, "S1", "P1")["records"]["P-DEPTH"]["defaultValue"]["value"], "0")

    def test_scope_and_duplicate_ids_do_not_select_a_winner(self):
        source = records()
        source.append(deepcopy(source[0]))
        source[2]["baseSnapshotId"] = "S2"
        source[3]["profileId"] = "P2"
        catalog = configuration_catalog(source, "S1", "P1")
        self.assertEqual(catalog["records"], {})
        self.assertEqual(sorted(f["rule"] for f in catalog["findings"]),
                         ["duplicate-id", "duplicate-id", "snapshot-profile-mismatch",
                          "snapshot-profile-mismatch", "unresolved-ref"])

    def test_invalid_parameter_excludes_dependent_profile(self):
        source = records()
        source[0]["defaultValue"] = dict(type="integer", value="01")
        catalog = configuration_catalog(source, "S1", "P1", anchor_ids=["A-2"])
        self.assertNotIn("P-DEPTH", catalog["records"])
        self.assertNotIn("CP-1", catalog["records"])
        self.assertIn("schema", [f["rule"] for f in catalog["findings"]])
        self.assertIn("unresolved-ref", [f["rule"] for f in catalog["findings"]])
        self.assertEqual(catalog["provenance"]["VC-1"], "unknown")
        self.assertIn("unresolved-anchor", [f["rule"] for f in catalog["findings"]])

    def test_no_scope_is_unknown(self):
        self.assertEqual(configuration_catalog(records(), None, "P1")["status"], "unknown")
