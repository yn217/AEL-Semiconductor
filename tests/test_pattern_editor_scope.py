"""Independent checks for profile, references and stale checker links in docs/68 drafts."""
import tests  # checkout bootstrap
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
import pattern_editor_model as editor


class PatternEditorScope(unittest.TestCase):
    def setUp(self):
        model = model_loader.load(ROOT / "examples/async_fifo")
        self.draft = editor.new_draft(model.records["VP-AF-04"])
        self.obligations = {k: v for k, v in model.records.items() if v["kind"] == "VerificationObligation"}
        self.requirements = {k for k, v in model.records.items() if v["kind"] == "Requirement"}

    def test_review_checks_profile_revision_and_catalogs(self):
        self.assertEqual(editor.check_review(self.draft, 1, "default", self.obligations, self.requirements), [])
        self.assertEqual(editor.check_review(self.draft, 1, "other", self.obligations, self.requirements)[0]["ruleId"],
                         "PROFILE-001")
        self.assertEqual(editor.check_review(self.draft, 1, "default", None, self.requirements)[0]["ruleId"],
                         "REF-UNKNOWN")
        with self.assertRaises(editor.DraftError):
            editor.check_review(self.draft, 2, "default", self.obligations, self.requirements)
        with self.assertRaises(editor.DraftError):
            editor.check_review(self.draft, True, "default", self.obligations, self.requirements)

    def test_changed_checkpoint_cannot_inherit_approved_checker(self):
        trace = {"kind": "Trace", "id": "TR-1", "relation": "observed_by",
                 "from": {"id": "VP-AF-04", "fieldId": "CP-01"}, "to": {"id": "CHK"}}
        args = dict(existing_observables=["full", "empty"], approved_trace_ids={"TR-1"}, traces=[trace])
        self.assertEqual(editor.observation_status(self.draft, "CP-01", **args)["checkerLink"], "approved")
        editor.set_expected(self.draft, "CP-01", "changed expectation")
        self.assertEqual(editor.observation_status(self.draft, "CP-01", **args)["checkerLink"], "stale")
        self.assertEqual(self.draft["base"]["expected"][0]["id"], "CP-01")

    def test_tbd_variants_cannot_be_reviewed(self):
        editor.set_expected(self.draft, "CP-01", "  tbd  ")
        self.assertIn("expected-tbd", [d["code"] for d in editor.check(self.draft)])
        self.assertIn("EXPECTED-TBD", [d["ruleId"] for d in
                      editor.check_review(self.draft, 1, "default", self.obligations, self.requirements)])


if __name__ == "__main__":
    unittest.main()
