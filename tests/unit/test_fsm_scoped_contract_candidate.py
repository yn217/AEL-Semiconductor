"""Focused tests for scope-bound FSM candidate checks."""
import unittest

from test_fsm_contract_model import good
from sael.core.fsm_scoped_contract_candidate import check_scoped_fsm_candidates


def check(records, **overrides):
    scope = dict(snapshot="SNAP1", profile="default", instance_path=["top", "u_ctl"],
                 anchor_ids={"ANC-1", "ANC-2", "ANC-3"})
    scope.update(overrides)
    return check_scoped_fsm_candidates(records, **scope)


class ScopedFsmCandidateTest(unittest.TestCase):
    def test_candidate_preserves_unknowns_and_approval_boundary(self):
        records = good()
        result = check(records)
        self.assertEqual(result["status"], "candidate")
        self.assertEqual(result["summaries"]["FSM-A"]["illegalStatePolicy"], "unknown")
        self.assertFalse(result["approved"])
        self.assertEqual(records, good())
        unchecked = check(records, anchor_ids=None)
        self.assertEqual(len(unchecked["unchecked"]), len(records))

    def test_homogeneous_stale_scope_is_rejected(self):
        for scope in (dict(snapshot="SNAP2"), dict(profile="other"), dict(instance_path=["top", "u_other"])):
            with self.subTest(scope=scope):
                result = check(good(), **scope)
                self.assertEqual(result["summaries"], {})
                self.assertEqual(result["status"], "invalid")
                self.assertTrue(all(d[0] == "FSM-SCOPE" for d in result["diagnostics"]))

    def test_priority_and_reset_anchors_resolve_against_catalog(self):
        records = good()
        records[3]["priority"] = dict(status="defined", value=0)
        records[3]["priorityAnchors"] = ["ANC-2"]
        result = check(records, anchor_ids={"ANC-1"})
        self.assertEqual(result["summaries"], {})
        self.assertEqual({d[1] for d in result["diagnostics"] if d[0] == "FSM-ANCHOR"}, {"FSM-A", "T-START"})

    def test_existing_schema_and_semantic_errors_propagate(self):
        records = good()
        records[1].pop("encoding")
        self.assertEqual(check(records)["diagnostics"][0][0], "FSM-SCH")
        records = good()
        records[2]["encoding"]["value"] = "0"
        self.assertIn("FSM-ENC", [d[0] for d in check(records)["diagnostics"]])
        self.assertEqual(check(records)["summaries"], {})

    def test_reset_state_must_resolve_in_the_same_instance(self):
        records = good()
        records[1]['instancePath'] = ['top', 'other']
        result = check(records)
        self.assertEqual(result['status'], 'invalid')
        self.assertEqual(result['summaries'], {})
        from model_loader import check_fsm_candidates
        summary, _ = check_fsm_candidates(records)
        self.assertIsNone(summary['FSM-A']['initialState'])

    def test_missing_scope_is_unknown(self):
        self.assertEqual(check(good(), instance_path=[])["status"], "unknown")
        self.assertEqual(check([])["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
