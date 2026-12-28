import unittest
from sael.analysis.fsm_view_model import preview_draft

class DraftDiagnosticTest(unittest.TestCase):
    def test_draft_reports_duplicate_without_claiming_overlap(self):
        fsm=dict(id="F",states=[dict(id="S",initial=True),dict(id="T")],
                 transitions=[{"id":"A","from":"S","to":"T","guard":"x"},
                              {"id":"B","from":"S","to":"S","guard":"x"}])
        result=preview_draft(fsm)["coreDiagnostics"]
        self.assertEqual(result["guard-duplicate"],dict(state="issue",refs=["A","B"]))
        self.assertEqual(result["priority-missing"]["state"],"issue")
        self.assertNotIn("guard-overlap",result)
        with self.assertRaises(ValueError):
            preview_draft(dict(id="F",states=[dict(id="S"),dict(id="S")]))
