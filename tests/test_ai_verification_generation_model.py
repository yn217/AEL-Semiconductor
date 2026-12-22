"""docs/81 7.1 target splitting tests (candidate contract)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_verification_generation_model as m
from verification_plan import VIEWPOINT_ORDER


def ob(oid, **kw):
    base = dict(id=oid, requirementId="REQ-1", acceptanceId="AC-1", viewpoint="FUNC", viewpointVersion=1,
                profileId="P1", applicability="applicable", reviewId=None, reason="x",
                condition="c" + oid, sourceAnchorRefs=["ANC-1"])
    return dict(base, **kw)


class Targets(unittest.TestCase):
    def test_join_and_key(self):
        cases = [dict(id="C1", obligationRef="OB1", expectations=[dict(id="E1", expected="full=1"), dict(id="E2", expected="TBD")])]
        r = m.split_targets([ob("OB1")], cases, "P1")
        keys = [t["key"] for t in r["targets"]]
        self.assertEqual(keys, [("OB1", "P1", None, None, 1), ("OB1", "P1", "C1", "E1", 1), ("OB1", "P1", "C1", "E2", 1)])
        self.assertEqual([t["state"] for t in r["targets"]], ["generatable", "generatable", "spec_undecided"])

    def test_unregistered_case_becomes_proposal(self):
        r = m.split_targets([ob("OB1")], [dict(id="C9", obligationRef=None), dict(id="C8", obligationRef="NOPE")], "P1")
        self.assertEqual([p["caseId"] for p in r["proposals"]], ["C9", "C8"])
        self.assertEqual(len(r["targets"]), 1)

    def test_states_are_distinguished(self):
        self.assertEqual(m.classify(ob("A", applicability="NA", reviewId="REV-1"))[0], "not_applicable_candidate")
        self.assertEqual(m.classify(ob("A", applicability="NA"))[0], "spec_undecided")
        self.assertEqual(m.classify(ob("A", applicability="undecided"))[0], "spec_undecided")
        self.assertEqual(m.classify(ob("A", sourceAnchorRefs=[]))[0], "insufficient_material")
        self.assertEqual(m.classify(ob("A", viewpoint="ZZZ"))[0], "spec_undecided")

    def test_duplicates_are_merge_candidates_not_removed(self):
        r = m.split_targets([ob("OB1", condition="same"), ob("OB2", condition="same"), ob("OB3")], [], "P1")
        self.assertEqual(r["mergeCandidates"], [["OB1", "OB2"]])
        self.assertEqual(len(r["targets"]), 3)

    def test_profile_and_version_differences(self):
        r = m.split_targets([ob("OB1"), ob("OB2", profileId="P2"), ob("OB3", viewpointVersion=2)], [], "P1")
        self.assertEqual([t["key"][0] for t in r["targets"]], ["OB1", "OB3"])
        self.assertEqual(r["targets"][1]["key"][4], 2)
        other = m.split_targets([ob("OB1")], [dict(id="C", obligationRef="OB1", profileId="P2")], "P1")
        self.assertEqual(len(other["targets"]), 1)

    def test_invalid_keys_and_duplicates(self):
        with self.assertRaises(ValueError):
            m.target_key("OB1", "P1", None, "E1")
        with self.assertRaises(ValueError):
            m.target_key("", "P1")
        with self.assertRaises(ValueError):
            m.target_key("OB1", "P1", viewpoint_version=0)
        with self.assertRaises(ValueError):
            m.split_targets([ob("OB1"), ob("OB1")], [], "P1")

    def test_seventeen_viewpoints(self):
        scope = m.condition_viewpoints({"FUNC", "RDC"})
        self.assertEqual(len(scope), 17)
        self.assertEqual(scope["RDC"], "applicable")
        self.assertEqual(scope["CDC"], "not_assessed")
        with self.assertRaises(ValueError):
            m.condition_viewpoints({"CDC/RDC"})

    def test_schema_enums_match(self):
        schema = json.loads((ROOT / "schemas/ai-verification-generation-candidate.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(tuple(schema["properties"]["viewpoint"]["enum"]), VIEWPOINT_ORDER)
        self.assertEqual(tuple(schema["properties"]["state"]["enum"]), m.STATES)


if __name__ == "__main__":
    unittest.main()
