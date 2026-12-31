import unittest

from test_configuration_catalog_335 import records
from sael.core.configuration_analysis_bridge import resolve_configuration_records


def run(values, **kw):
    scope = dict(snapshotId="S1", profileId="P1", instancePath=["top"], sourceAnchorRefs=["A-1"])
    options = dict(snapshot="S1", profile="P1", types={"T-INT": dict(scope, kind="Type", type="UInt")},
                   expressions={"E-1": dict(scope, kind="Predicate", text="DEPTH >= 1")},
                   anchor_ids={"A-1"})
    options.update(kw)
    return resolve_configuration_records(values, "CP-1", **options)


class ConfigurationAnalysisBridgeTest(unittest.TestCase):
    def test_binding_and_predicate_use_explicit_references(self):
        result = run(records())
        self.assertEqual(result["status"], "legal")
        self.assertEqual(result["parameters"]["DEPTH"]["value"], 3)
        self.assertEqual(result["parameters"]["DEPTH"]["source"], "profile_override")
        self.assertEqual(result["constraints"][0]["constraintRef"], "VC-1")
        self.assertFalse(result["approved"])

    def test_unknown_binding_does_not_fall_back_to_default(self):
        values = records()
        values[1]["parameterBindings"][0]["value"] = dict(type="unknown")
        result = run(values)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["parameters"]["DEPTH"]["source"], "profile_override")
        self.assertNotIn("DEPTH", result["values"])

    def test_foreign_predicate_and_scope_are_not_legal(self):
        result = run(records(), expressions={"E-1": dict(snapshotId="old", profileId="P1", text="1 == 1")})
        self.assertEqual(result["constraints"][0]["legalStatus"], "unknown")
        self.assertEqual(run(records(), snapshot="S2")["status"], "unknown")
        self.assertEqual(run(records(), anchor_ids={"OTHER"})["status"], "unknown")
        self.assertEqual(run(records(), anchor_ids=None)["status"], "unknown")

    def test_foreign_instance_and_unanchored_type_are_unknown(self):
        scope = dict(snapshotId="S1", profileId="P1", instancePath=["other"], sourceAnchorRefs=["A-1"])
        result = run(records(), types={"T-INT": dict(scope, kind="Type", type="UInt")})
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["referenceStatus"]["T-INT"], "unknown")
        scope["instancePath"] = ["top"]
        scope["sourceAnchorRefs"] = ["missing"]
        self.assertEqual(run(records(), types={"T-INT": dict(scope, kind="Type", type="UInt")})["status"], "unknown")

    def test_cross_instance_parameter_binding_is_rejected(self):
        values = records()
        values[0]["instancePath"] = ["other"]
        result = run(values)
        self.assertEqual(result["status"], "unknown")
        self.assertIn("instance-mismatch", {f["rule"] for f in result["findings"]})

    def test_result_and_compile_links_do_not_cross_scope(self):
        values = records()
        values[1]["compileProfileRef"] = "CP-BUILD"
        values[3]["evidenceRefs"] = ["EV-1"]
        scope = dict(snapshotId="S1", profileId="P1", instancePath=["top"], sourceAnchorRefs=["A-1"])
        refs = [dict(scope, id="CP-BUILD", kind="CompileProfile"),
                dict(scope, id="EV-1", kind="EvidenceRun", instancePath=["other"])]
        result = run(values, reference_records=refs)
        self.assertEqual(result["referenceLinks"]["CP-1"][0]["status"], "resolved")
        self.assertEqual(result["referenceLinks"]["VR-1"][0]["status"], "scope-mismatch")
        self.assertFalse(result["approved"])
        self.assertEqual(run(values)["status"], "unknown")
        self.assertEqual(run(values, reference_records=refs + [refs[0]])["status"], "unknown")

    def test_incompatible_binding_is_illegal(self):
        values = records()
        values[1]["parameterBindings"][0]["value"] = dict(type="string", value="3")
        self.assertEqual(run(values)["parameters"]["DEPTH"]["legalStatus"], "illegal")

    def test_default_type_is_checked_without_override(self):
        values = records()
        values[1]["parameterBindings"] = []
        values[0]["defaultValue"] = dict(type="string", value="3")
        result = run(values)
        self.assertEqual(result["parameters"]["DEPTH"]["legalStatus"], "illegal")
        self.assertNotIn("DEPTH", result["values"])


if __name__ == "__main__":
    unittest.main()
