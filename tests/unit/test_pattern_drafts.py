import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pattern_drafts as pd
import pattern_diff

PATTERN = json.loads((ROOT / "examples/sync_fifo/.sael/patterns/VP-FIFO-001-01.json").read_text(encoding="utf8"))
OBS = {"OB-001-01-01": dict(requirementId="REQ-FIFO-001", profileId="default"),
       "OB-001-01-02": dict(requirementId="REQ-FIFO-008", profileId="default")}
REQS = {"REQ-FIFO-001", "REQ-FIFO-008"}


def make():
    p = copy.deepcopy(PATTERN)
    p["expected"][1]["obligationRefs"] = ["OB-001-01-02"]
    return pd.create_from_case(p, 1, "CASE-1", "EXP-1", ["ANC-1"])


class PatternDraftTests(unittest.TestCase):
    def test_deleted_ids_are_not_reissued(self):
        draft = make()
        first = pd.duplicate_row(draft, "expected", draft["pattern"]["expected"][0]["id"])
        pd.delete_row(draft, "expected", first)
        second = pd.duplicate_row(draft, "expected", draft["pattern"]["expected"][0]["id"])
        self.assertNotEqual(first, second)

    def test_origin_saved_and_required(self):
        self.assertEqual(make()["origin"], dict(caseId="CASE-1", expectationId="EXP-1", sourceRefs=["ANC-1"]))
        for args in (("", "E", ["A"]), ("C", "E", []), ("C", "E", [""])):
            with self.assertRaises(pd.PatternDraftError):
                pd.create_from_case(PATTERN, 1, *args)

    def test_valid_draft_has_no_diagnostics(self):
        self.assertEqual(pd.validate(make(), 1, OBS, REQS), [])

    def test_duplicate_gets_new_id_and_move_keeps_ids(self):
        d = make()
        new = pd.duplicate_row(d, "stimulus", "ST-01")
        self.assertNotEqual(new, "ST-01")
        pd.move_row(d, "stimulus", "ST-01", 1)
        self.assertEqual([s["id"] for s in d["pattern"]["stimulus"]], [new, "ST-01"])
        with self.assertRaises(pd.PatternDraftError):
            pd.move_row(d, "stimulus", new, -1)
        diff = pattern_diff.changes(PATTERN, d["pattern"])
        self.assertEqual([(c["path"], c["kind"]) for c in diff], [("/stimulus/" + new, "add")])

    def test_delete_referenced_rows_rejected_and_listed(self):
        d = make()
        with self.assertRaises(pd.PatternDraftError) as cm:
            pd.delete_row(d, "stimulus", "ST-01")
        self.assertIn("CP-01", str(cm.exception))
        self.assertEqual(len(d["pattern"]["stimulus"]), 1)
        extra = pd.add_row(d, "stimulus", dict(event="e", repeat=1, action="a"))
        pd.delete_row(d, "stimulus", extra)
        with self.assertRaises(pd.PatternDraftError):
            pd.delete_row(d, "expected", "CP-01", external=[("trace", "TR-1", "CP-01")])

    def test_new_checkpoint_is_tbd_and_unapprovable(self):
        d = make()
        cid = pd.add_row(d, "expected", dict(stimulusRef="ST-01"))
        self.assertNotIn(cid, ("CP-01", "CP-02"))
        msgs = [x["message"] for x in pd.validate(d, 1, OBS, REQS)]
        self.assertTrue(any("TBD" in m for m in msgs))
        with self.assertRaises(pd.PatternDraftError):
            pd.add_row(d, "expected", dict(stimulusRef="MISSING"))

    def test_vp_and_ref_checks(self):
        d = make()
        d["pattern"]["expected"][0]["observables"] = []
        d["pattern"]["expected"][1]["obligationRefs"] = ["OB-NOPE"]
        rules = {x["ruleId"] for x in pd.validate(d, 1, OBS, REQS)}
        self.assertEqual(rules, {"VP-001", "REF-001", "VP-002"})
        self.assertIn("REV-001", {x["ruleId"] for x in pd.validate(make(), 2, OBS, REQS)})
        d = make()
        d["pattern"]["profiles"] = ["other"]
        self.assertIn("VP-001", {x["ruleId"] for x in pd.validate(d, 1, OBS, REQS)})

    def test_related_obligations_unknown_not_guessed(self):
        d = make()
        rel = pd.related_obligations(d, "ST-01", {"OB-001-01-01": OBS["OB-001-01-01"]})
        self.assertEqual([r["status"] for r in rel], ["known", "unknown"])
        self.assertIsNone(rel[1]["requirementId"])
        with self.assertRaises(pd.PatternDraftError):
            pd.related_obligations(d, "NOPE", OBS)


if __name__ == "__main__":
    unittest.main()
