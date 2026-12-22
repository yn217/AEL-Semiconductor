from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rtl_intent_extraction import check_candidate, check_target, select_input

SCOPE = {"blackbox": "absent", "encrypted": "absent", "unexpandedGenerate": "absent", "dynamicCall": "absent"}


def target(**kw):
    base = {"kind": "rtl_extraction_target", "snapshotId": "snap1", "profileId": "prof1",
            "instanceRef": None, "processRef": None,
            "symbolRefs": [{"name": "full", "width": 1, "widthSource": "syntax_literal"}],
            "parseLevel": "L1", "coveredScope": dict(SCOPE)}
    base.update(kw)
    return base


def candidate(**kw):
    base = {"kind": "implemented_behavior_candidate", "id": "c1", "origin": "rtl_observation",
            "guardRefs": ["g1"], "readRefs": ["full"], "writeRefs": ["wr_ok"], "effectRefs": [],
            "timing": "unknown",
            "sourceSpans": [{"artifactId": "rtl", "snapshotId": "snap1", "byteStart": 0, "byteEnd": 5,
                             "contentDigest": "a" * 64}],
            "parseQuality": "syntax_only", "limitations": [], "matchedRequirementRefs": []}
    base.update(kw)
    return base


class RtlIntentExtractionModelTest(unittest.TestCase):
    def test_valid_syntax_target_and_candidate(self):
        self.assertEqual(check_target(target()), [])
        self.assertEqual(check_candidate(candidate(), target()), [])

    def test_valid_elaborated_target(self):
        t = target(parseLevel="elaborated", elaboratedIrRef="ir1", instanceRef="top.u_fifo",
                   symbolRefs=[{"name": "full", "width": 4, "widthSource": "elaborated"}])
        self.assertEqual(check_target(t), [])
        self.assertEqual(check_candidate(candidate(parseQuality="complete"), t), [])

    def test_syntax_target_rejects_inferred_instance_and_width(self):
        self.assertTrue(check_target(target(instanceRef="top.u")))
        self.assertTrue(check_target(target(symbolRefs=[{"name": "a", "width": 8, "widthSource": "elaborated"}])))
        self.assertTrue(check_target(target(symbolRefs=[{"name": "a", "width": 8, "widthSource": "unknown"}])))
        self.assertEqual(check_target(target(symbolRefs=[{"name": "a", "width": None, "widthSource": "unknown"}])), [])

    def test_elaborated_requires_ir_ref(self):
        self.assertTrue(check_target(target(parseLevel="elaborated")))
        self.assertTrue(check_target(target(elaboratedIrRef="ir1")))

    def test_scope_must_be_explicit(self):
        t = target()
        del t["coveredScope"]["blackbox"]
        self.assertTrue(check_target(t))
        t = target()
        t["coveredScope"]["dynamicCall"] = "maybe"
        self.assertTrue(check_target(t))

    def test_blackbox_prevents_complete_and_needs_limitation(self):
        t = target(parseLevel="elaborated", elaboratedIrRef="ir1")
        t["coveredScope"]["blackbox"] = "present"
        self.assertTrue(check_candidate(candidate(parseQuality="complete", limitations=["blackbox u_ip"]), t))
        self.assertTrue(check_candidate(candidate(parseQuality="partial"), t))
        self.assertEqual(check_candidate(candidate(parseQuality="partial", limitations=["blackbox u_ip"]), t), [])

    def test_unknown_scope_is_not_complete(self):
        t = target(parseLevel="elaborated", elaboratedIrRef="ir1")
        t["coveredScope"]["encrypted"] = "unknown"
        self.assertTrue(check_candidate(candidate(parseQuality="complete"), t))

    def test_syntax_target_cannot_be_complete(self):
        self.assertTrue(check_candidate(candidate(parseQuality="complete"), target()))

    def test_candidate_origin_and_required_fields(self):
        self.assertTrue(check_candidate(candidate(origin="spec"), target()))
        c = candidate()
        del c["timing"]
        self.assertTrue(check_candidate(c, target()))
        self.assertTrue(check_candidate(candidate(timing="priority_first"), target()))
        self.assertTrue(check_candidate(candidate(sourceSpans=[]), target()))

    def test_snapshot_mismatch_and_bad_span(self):
        c = candidate()
        c["sourceSpans"][0]["snapshotId"] = "snap2"
        self.assertTrue(check_candidate(c, target()))
        c = deepcopy(candidate())
        c["sourceSpans"][0]["byteStart"] = 9
        self.assertTrue(check_candidate(c, target()))

    def test_select_input_prefers_elaborated(self):
        syntax = target()
        elab = target(parseLevel="elaborated", elaboratedIrRef="ir1")
        self.assertEqual(select_input([syntax, elab]), [elab])
        self.assertEqual(select_input([syntax]), [syntax])


if __name__ == "__main__":
    unittest.main()
