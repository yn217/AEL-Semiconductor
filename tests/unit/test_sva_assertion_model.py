import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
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
        self.bad(dict(PROP, kind="unknown"))
        self.bad(dict(PROP, implicationKind="invented"))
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


import sva_assertion as sa

SEM = dict(ref="tool-v1", tool="simtool", toolVersion="1.0",
           counting=dict(vacuousCount="excluded_from_attemptCount", disabledCount="included_in_attemptCount",
                         pendingCount="unspecified"))


class ToolSemanticsContract(unittest.TestCase):
    def test_valid_entry_resolves_only_from_registry(self):
        self.assertEqual(sa.validate_tool_semantics(SEM), [])
        self.assertEqual(sa.resolve_tool_semantics("tool-v1", {"tool-v1": SEM}), SEM)

    def test_unregistered_or_mismatched_ref_is_unresolved(self):
        self.assertIsNone(sa.resolve_tool_semantics("tool-v1", {}))
        self.assertIsNone(sa.resolve_tool_semantics("tool-v1"))
        self.assertIsNone(sa.resolve_tool_semantics("tool-v2", {"tool-v2": SEM}))
        self.assertIsNone(sa.resolve_tool_semantics(None, {"tool-v1": SEM}))

    def test_invalid_entries(self):
        counting = SEM["counting"]
        for bad in ([], dict(SEM, ref=""), dict(SEM, toolVersion=None), dict(SEM, extra=1),
                    dict(SEM, counting=dict(counting, pendingCount="maybe")),
                    dict(SEM, counting={k: v for k, v in counting.items() if k != "pendingCount"})):
            self.assertTrue(sa.validate_tool_semantics(bad), bad)
        self.assertIsNone(sa.resolve_tool_semantics("tool-v1", {"tool-v1": dict(SEM, tool="")}))


class VersionAndProfileSeparation(unittest.TestCase):
    INSTANCE = dict(kind="assert", instanceRef="u_fifo.a1", profileId="default")

    def summary(self, **kw):
        return dict(ATT, attemptCount=5, nonvacuousPassCount=5, vacuousCount=0, failCount=0,
                    disabledCount=0, pendingCount=0, snapshot="s1", profileId="default", **kw)

    def test_non_execution_and_conflicting_instance_profile(self):
        for flag in (dict(demo=True), dict(status="not_run")):
            result = sa.evaluate_assertion(self.INSTANCE, dict(self.summary(), **flag), "s1", "default")
            self.assertEqual((result["status"], result["autoPass"]), ("not_run", False))
        result = sa.evaluate_assertion(dict(self.INSTANCE, profileId="other"), self.summary(), "s1", "default")
        self.assertEqual(result["reason"], "snapshot_or_profile_mismatch")

    def test_same_tool_semantics_is_interpreted(self):
        r = sa.evaluate_assertion(self.INSTANCE, self.summary(), "s1", "default", "tool-v1")
        self.assertEqual(r["status"], "nonvacuous_pass")

    def test_other_tool_semantics_not_interpreted(self):
        s = dict(self.summary(), toolSemanticsRef="tool-v2")
        r = sa.evaluate_assertion(self.INSTANCE, s, "s1", "default", "tool-v1")
        self.assertEqual((r["status"], r["reason"]), ("unknown", "tool_semantics_mismatch"))
        missing = {k: v for k, v in self.summary().items() if k != "toolSemanticsRef"}
        self.assertEqual(sa.evaluate_assertion(self.INSTANCE, missing, tool_semantics="tool-v1")["status"], "unknown")

    def test_other_version_or_profile_not_interpreted(self):
        self.assertEqual(sa.evaluate_assertion(self.INSTANCE, self.summary(), "s2")["reason"],
                         "snapshot_or_profile_mismatch")
        other = dict(self.summary(), profileId="other")
        self.assertEqual(sa.evaluate_assertion(self.INSTANCE, other, "s1", "default")["reason"],
                         "snapshot_or_profile_mismatch")

    def test_partition_never_mixes_summaries(self):
        a = self.summary()
        groups = sa.partition_attempt_summaries([
            a, dict(a, runId="R2"), dict(a, toolSemanticsRef="tool-v2"), dict(a, snapshot="s2"),
            dict(a, profileId="other")])
        self.assertEqual(sorted(len(v) for v in groups.values()), [1, 1, 1, 2])
        self.assertEqual(sa.partition_attempt_summaries([]), {})


class PrecedenceIsNotInvented(unittest.TestCase):
    INSTANCE = dict(kind="assert", instanceRef="i1", profileId="p")

    def ev(self, **kw):
        s = dict(assertionInstanceRef="i1", attemptCount=5, nonvacuousPassCount=5, vacuousCount=0,
                 failCount=0, disabledCount=0, pendingCount=0)
        s.update(kw)
        return sa.evaluate_assertion(self.INSTANCE, s)

    def test_single_conditions_stay_determined(self):
        self.assertEqual(self.ev(failCount=1)["status"], "failed")
        self.assertEqual(self.ev(pendingCount=1)["status"], "pending")
        self.assertEqual(self.ev(attemptCount=0, nonvacuousPassCount=0)["status"], "attempt0")
        self.assertEqual(self.ev(nonvacuousPassCount=0, disabledCount=5)["status"], "disabled")
        self.assertEqual(self.ev(nonvacuousPassCount=0, vacuousCount=5)["status"], "vacuous_only")

    def test_overlapping_conditions_are_unknown_with_all_listed(self):
        r = self.ev(failCount=1, pendingCount=1)
        self.assertEqual((r["status"], r["reason"]), ("unknown", "status_precedence_unspecified"))
        self.assertEqual(r["conditions"], ["failed", "pending"])
        r = self.ev(nonvacuousPassCount=0, vacuousCount=3, disabledCount=5)
        self.assertEqual((r["status"], r["conditions"]), ("unknown", ["disabled", "vacuous_only"]))
        self.assertFalse(r["autoPass"])

    def test_unclassifiable_counts_are_unknown(self):
        r = self.ev(nonvacuousPassCount=0)
        self.assertEqual((r["status"], r["reason"]), ("unknown", "counts_not_classifiable"))


if __name__ == "__main__":
    unittest.main()
