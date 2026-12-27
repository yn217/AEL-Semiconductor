import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.interface_registration_candidate import interface_registration_preview


class InterfaceRegistrationCandidateTest(unittest.TestCase):
    def setUp(self):
        self.channels = [dict(id="A", snapshot="S", profile="P", features=["valid", "ready"],
                              clauses={"valid_ready": {"accept": dict(value=True, sourceAnchors=["REQ"])}})]

    def preview(self, **changes):
        args = dict(snapshot="S", profile="P", selected_ids=["A:valid_ready"],
                    obligation_mapping={}, known_obligations={"OB"})
        args.update(changes)
        return interface_registration_preview("T", self.channels, **args)

    def test_explicit_registration_and_obligation_mapping(self):
        row = self.preview()["rows"][0]
        result = self.preview(obligation_mapping={row["id"]: ["OB"]})
        self.assertEqual(result["rows"][0]["obligationRefs"], ["OB"])
        item = next(i for i in result["exploration"] if i["id"] == "A:valid_ready")
        self.assertEqual((item["status"], item["obligationRefs"]), ("registered", ["OB"]))
        self.assertEqual(item["expectations"]["accept"]["status"], "stated")
        self.assertEqual(item["expectations"]["error"]["status"], "unknown")
        self.assertFalse(result["executionEvidence"])
        self.assertFalse(result["rows"][0]["verified"])

    def test_unknown_obligation_is_not_a_pass(self):
        row = self.preview()["rows"][0]
        result = self.preview(obligation_mapping={row["id"]: ["MISSING"]})
        self.assertEqual(result["rows"][0]["obligationRefs"], [])
        self.assertEqual(result["obligationDetails"][0]["obligationState"], "unknown_obligation")

    def test_unexplored_unknown_and_scope_are_distinct(self):
        for changes in (dict(snapshot="S2"), dict(profile="P2"), dict(selected_ids=["A:reset"]),
                        dict(obligation_mapping={"missing": ["OB"]})):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.preview(**changes)
        result = self.preview()
        states = {i["status"] for i in result["exploration"]}
        self.assertTrue({"registered", "unexplored", "unknown"} <= states)


if __name__ == "__main__":
    unittest.main()
