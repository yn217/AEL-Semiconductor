import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pattern_to_uvm as uvm

PATTERN = json.loads((ROOT / "examples/sync_fifo/.sael/patterns/VP-FIFO-003-03.json").read_text(encoding="utf8"))
B = {"itemType": "fifo_item", "vifType": "fifo_if",
     "stimulus": {"ST-01": {"sourceAnchorRefs": ["A-FIFO-003"], "assignments": [{"signal": "wr_en", "value": 1}, {"signal": "rd_en", "value": 1}]}},
     "checkpoints": {"CP-01": {"preconditionRefs": ["PRE-01"], "sourceAnchorRefs": ["A-FIFO-003"]},
                     "CP-04": {"preconditionRefs": ["PRE-01"]}}}


def roles(r):
    return {a["id"]: a for a in r["artifacts"]}


class PatternToUvmTests(unittest.TestCase):
    def test_malformed_reference_lists_and_duplicate_assignments_are_not_generated(self):
        for refs in ("PRE-01", None, ["PRE-01", "PRE-01"], [1]):
            with self.subTest(refs=refs):
                b = copy.deepcopy(B)
                b["checkpoints"]["CP-01"]["preconditionRefs"] = refs
                result = uvm.convert(PATTERN, b)
                self.assertNotIn("mon_CP_01", roles(result))
                self.assertTrue(any(x.get("checkpointRef") == "CP-01" for x in result["unsupported"]))
        b = copy.deepcopy(B)
        b["stimulus"]["ST-01"]["assignments"] += [dict(signal="wr_en", value=0)]
        self.assertNotIn("seq_ST_01", roles(uvm.convert(PATTERN, b)))

    def test_missing_precondition_binding_is_explicit(self):
        b = copy.deepcopy(B)
        b['checkpoints']['CP-01']['preconditionRefs'] = []
        r = uvm.convert(PATTERN, b)
        self.assertNotIn('mon_CP_01', roles(r))
        self.assertTrue(any(x.get('checkpointRef') == 'CP-01' for x in r['needsInput']))

    def test_normal_conversion_keeps_ids_and_marks_gaps(self):
        r = uvm.convert(PATTERN, B)
        a = roles(r)
        self.assertEqual(set(a), {"seq_ST_01", "drv_VP_FIFO_003_03", "mon_CP_01", "mon_CP_04"})
        self.assertEqual(r["status"], "partial")
        self.assertEqual(a["seq_ST_01"]["status"], "draft")
        self.assertEqual(a["seq_ST_01"]["sourceMap"]["sourceAnchorRefs"], ["A-FIFO-003"])
        self.assertIn("req.wr_en = 1;", a["seq_ST_01"]["text"])
        self.assertIn("repeat (1)", a["seq_ST_01"]["text"])
        self.assertEqual(a["drv_VP_FIFO_003_03"]["status"], "stub")
        sm = a["mon_CP_01"]["sourceMap"]
        self.assertEqual((sm["patternRef"], sm["checkpointRef"], sm["stimulusRef"], sm["checkpointPreconditionRefs"],
                          sm["observationRefs"], sm["obligationRefs"], sm["sourceAnchorRefs"]),
                         ("VP-FIFO-003-03", "CP-01", "ST-01", ["PRE-01"], ["wr_accept"], ["OB-003-03-01"],
                          ["A-FIFO-003"]))
        self.assertEqual(a["mon_CP_04"]["sourceMap"]["observationRefs"], ["wr_accept", "rd_accept"])
        self.assertEqual(a["seq_ST_01"]["sourceMap"]["checkpointRefs"],
                         ["CP-01", "CP-02", "CP-03", "CP-04", "CP-05"])
        self.assertEqual(r["unmappedCheckpointRefs"], ["CP-01", "CP-02", "CP-03", "CP-04", "CP-05"])
        self.assertEqual({u["checkpointRef"] for u in r["needsInput"]}, {"CP-02", "CP-03", "CP-05"})
        self.assertEqual({u["checkpointRef"] for u in r["unconvertedSyntax"] if "checkpointRef" in u},
                         {"CP-01", "CP-02", "CP-03", "CP-04", "CP-05"})
        self.assertFalse(r["autoApproved"] or r["autoExecuted"])
        self.assertEqual((r["compileRefs"], r["controlRunRefs"], r["reviewRef"]), ([], [], None))

    def test_expectation_never_evaluated_so_draft_is_not_complete(self):
        r = uvm.convert(PATTERN, B)
        self.assertNotEqual(r["status"], "draft")
        self.assertIn("CP-01", r["unmappedCheckpointRefs"])
        self.assertIn(dict(checkpointRef="CP-01", field="expected", text="write不受理"), r["unconvertedSyntax"])

    def test_unused_stimulus_fields_are_explicit(self):
        r = uvm.convert(PATTERN, B)
        self.assertIn(dict(stimulusRef="ST-01", field="event", text="posedge clk sequence"), r["unconvertedSyntax"])
        self.assertIn(dict(stimulusRef="ST-01", field="action", text="wr_en=1, rd_en=1"), r["unconvertedSyntax"])
        self.assertFalse([u for u in r["unconvertedSyntax"] if u.get("field") == "repeat"])

    def test_unread_stimulus_field_on_rejected_repeat_is_explicit(self):
        p = copy.deepcopy(PATTERN)
        p["stimulus"][0]["repeat"] = 0
        r = uvm.convert(p, B)
        self.assertIn(dict(stimulusRef="ST-01", field="action", text="wr_en=1, rd_en=1"), r["unconvertedSyntax"])
        self.assertIn(dict(stimulusRef="ST-01", field="event", text="posedge clk sequence"), r["unconvertedSyntax"])

    def test_no_bindings_everything_unconverted_and_explicit(self):
        before = json.dumps(PATTERN, sort_keys=True)
        r = uvm.convert(PATTERN, {})
        self.assertEqual(r["status"], "needs_input")
        self.assertEqual([a["role"] for a in r["artifacts"]], ["driver_adapter"])
        self.assertEqual(r["artifacts"][0]["status"], "stub")
        self.assertEqual(r["unconvertedSyntax"][0], dict(stimulusRef="ST-01", text="wr_en=1, rd_en=1"))
        self.assertEqual(len(r["unmappedCheckpointRefs"]), 5)
        self.assertEqual(json.dumps(PATTERN, sort_keys=True), before)

    def test_invalid_inputs_rejected(self):
        for key, val in (("itemType", "a b; $fatal"), ("itemType", None)):
            r = uvm.convert(PATTERN, dict(B, **{key: val}))
            self.assertNotIn("seq_ST_01", roles(r))
            self.assertEqual(r["needsInput"][0]["stimulusRef"], "ST-01")
        for asg in ([{"signal": "wr_en", "value": 2}], [{"signal": "wr_en", "value": True}],
                    [{"signal": "x;y", "value": 1}], []):
            r = uvm.convert(PATTERN, dict(B, stimulus={"ST-01": {"assignments": asg}}))
            self.assertNotIn("seq_ST_01", roles(r))
        r = uvm.convert(PATTERN, dict(B, vifType="bad type"))
        self.assertFalse([a for a in r["artifacts"] if a["role"] == "monitor_adapter"])
        r = uvm.convert(PATTERN, dict(B, checkpoints={"CP-01": {"preconditionRefs": ["PRE-99"]}}))
        self.assertNotIn("mon_CP_01", roles(r))
        self.assertIn("preconditionRefs", r["unsupported"][0]["reason"])

    def test_post_timing_and_bad_repeat_and_unresolved_stimulus(self):
        r = uvm.convert(PATTERN, dict(B, checkpoints={"CP-05": {}}))
        self.assertNotIn("mon_CP_05", roles(r))
        self.assertIn("post", r["unsupported"][0]["reason"])
        for rep in (0, True, "1", 5000):
            p = copy.deepcopy(PATTERN)
            p["stimulus"][0]["repeat"] = rep
            r = uvm.convert(p, B)
            self.assertNotIn("seq_ST_01", roles(r), rep)
            self.assertEqual(r["unsupported"][0]["stimulusRef"], "ST-01")
        p = copy.deepcopy(PATTERN)
        p["expected"][0]["stimulusRef"] = "ST-99"
        self.assertNotIn("mon_CP_01", roles(uvm.convert(p, B)))

    def test_precondition_text_is_listed_as_unconverted(self):
        r = uvm.convert(PATTERN, B)
        self.assertIn(dict(preconditionRef="PRE-01", field="text", text="満杯、reset解除"), r["unconvertedSyntax"])

    def test_rejected_checkpoint_keeps_stimulus_observation_and_precondition_ids(self):
        cp = next(c for c in PATTERN["expected"] if c["id"] == "CP-05")
        r = uvm.convert(PATTERN, dict(B, checkpoints={"CP-05": {}}))
        rej = r["unsupported"][0]
        self.assertEqual((rej["checkpointRef"], rej["stimulusRef"], rej["observationRefs"], rej["preconditionRefs"]),
                         ("CP-05", cp["stimulusRef"], cp["observables"], ["PRE-01"]))

    def test_rejected_checkpoint_lists_expected_and_observables_as_unconverted(self):
        cp = next(c for c in PATTERN["expected"] if c["id"] == "CP-05")
        r = uvm.convert(PATTERN, dict(B, checkpoints={"CP-05": {}}))
        self.assertIn(dict(checkpointRef="CP-05", field="expected", text=cp["expected"]), r["unconvertedSyntax"])
        for o in cp["observables"]:
            self.assertIn(dict(checkpointRef="CP-05", field="observables", text=o), r["unconvertedSyntax"])
        self.assertIn("CP-05", r["unmappedCheckpointRefs"])

    def test_unbound_checkpoint_keeps_ids_and_lists_expected(self):
        r = uvm.convert(PATTERN, dict(B, checkpoints={}))
        ni = next(x for x in r["needsInput"] if x["checkpointRef"] == "CP-01")
        self.assertEqual((ni["stimulusRef"], ni["preconditionRefs"]), ("ST-01", ["PRE-01"]))
        self.assertIn(dict(checkpointRef="CP-01", field="expected", text="write不受理"), r["unconvertedSyntax"])

    def test_converted_monitor_lists_unused_timing(self):
        cp = next(c for c in PATTERN["expected"] if c["id"] == "CP-01")
        r = uvm.convert(PATTERN, B)
        self.assertIn(dict(checkpointRef="CP-01", field="timing", text=cp["timing"]), r["unconvertedSyntax"])

    def test_never_approved_or_executed(self):
        for b in (B, {}):
            r = uvm.convert(PATTERN, b)
            self.assertFalse(r["autoApproved"] or r["autoExecuted"])
            self.assertIn("driver requires explicit ready/valid clocking bindings; otherwise it is a stub", r["limitations"])


if __name__ == "__main__":
    unittest.main()

class StrictAssignmentTypeTest(unittest.TestCase):
    def test_non_integer_values_remain_unconverted(self):
        from sael.verification.pattern_to_uvm import _assignments
        for value in (True, 1.0, "1"):
            self.assertIsNone(_assignments([dict(signal="wr_en", value=value)]))
        self.assertEqual(_assignments([dict(signal="wr_en", value=1)]), [("wr_en", 1)])
