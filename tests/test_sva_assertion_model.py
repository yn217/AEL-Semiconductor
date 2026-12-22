import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sva_adapter as sva

SPAN = dict(startLine=3, startColumn=1, endLine=5, endColumn=20)
PROP = dict(id="P1", kind="assert", clockEvent="posedge clk", sourceSpans=[SPAN])
INST = dict(definitionRef="P1", bindTargetRef="u_fifo", instanceRef="u_fifo.a1", profileId="default")
ATT = dict(runId="R1", assertionInstanceRef="u_fifo.a1", toolSemanticsRef="tool-v1")


class SvaAssertionModel(unittest.TestCase):
    def ok(self, v):
        self.assertEqual(sva.validate_candidate(v), [])

    def bad(self, v):
        self.assertTrue(sva.validate_candidate(v), v)

    def test_valid_minimal_and_full(self):
        self.ok(PROP)
        self.ok(dict(PROP, disableCondition="rst", antecedentRef="A", consequentRef="B",
                     implicationKind="|=>", delayRange=dict(min=1, max=None)))
        self.ok(INST)
        self.ok(ATT)
        self.ok(dict(ATT, attemptCount=10, nonvacuousPassCount=None, vacuousCount=0,
                     failCount=1, disabledCount=0, pendingCount=None))

    def test_required_fields(self):
        for base in (PROP, INST, ATT):
            for key in base:
                v = copy.deepcopy(base)
                del v[key]
                self.bad(v)

    def test_unknown_field_and_empty_refs(self):
        self.bad(dict(PROP, extra=1))
        self.bad(dict(INST, instanceRef=""))
        self.bad(dict(ATT, toolSemanticsRef=""))
        self.bad(dict(PROP, sourceSpans=[]))

    def test_profile_difference(self):
        self.bad(dict(INST, profileId="bad profile"))

    def test_counts_boundaries(self):
        self.ok(dict(ATT, failCount=0))
        self.bad(dict(ATT, failCount=-1))
        self.bad(dict(ATT, failCount="1"))
        self.bad(dict(ATT, failCount=1.5))

    def test_span_and_delay_range(self):
        self.bad(dict(PROP, sourceSpans=[dict(SPAN, endLine=2)]))
        self.bad(dict(PROP, sourceSpans=[dict(SPAN, startLine=0)]))
        self.bad(dict(PROP, delayRange=dict(min=3, max=1)))
        self.bad(dict(PROP, delayRange=dict(min=-1, max=1)))
        self.bad(dict(PROP, delayRange=dict(min=1)))

    def test_non_object(self):
        self.bad([])
        self.bad("x")

    def test_missing_statistics_are_unknown_not_zero(self):
        stats = sva.attempt_statistics(dict(ATT, failCount=2, vacuousCount=None))
        self.assertEqual(stats["failCount"], 2)
        self.assertIsNone(stats["vacuousCount"])
        self.assertIsNone(stats["attemptCount"])


if __name__ == "__main__":
    unittest.main()
