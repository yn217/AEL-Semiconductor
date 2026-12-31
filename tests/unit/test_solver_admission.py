import unittest
from sael.analysis.solver_admission import admit_target, solve_approved_target


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.task = dict(id="T", kind="satisfiability", snapshotId="S", profileId="P",
                         variables={"a":dict(type="Bool", declarationRef="D", reviewState="approved", state="two")},
                         queries=["a == 1"], domain=[], assumptions=[])
        self.scope = dict(active_snapshot="S", active_profile="P",
                          approved_declarations={"D": dict(type="Bool", reviewState="approved", state="two")})

    def test_reusing_approved_id_for_different_declaration_is_rejected(self):
        self.task['variables']['a']['type'] = 'Int'
        self.task['variables']['a'].update(min=0, max=3)
        result = solve_approved_target(self.task, **self.scope)
        self.assertIsNone(result['witness'])
        self.assertIn('DECLARATION_UNAPPROVED', [i['code'] for i in result['diagnostics']])

    def test_approved_and_unapproved(self):
        self.assertEqual(admit_target(self.task, **self.scope)["status"], "supported")
        result = solve_approved_target(self.task, **dict(self.scope, approved_declarations=set()))
        self.assertEqual(result["status"], "unknown")
        self.assertIsNone(result["witness"])

    def test_four_state_and_dynamic_are_not_coerced(self):
        self.task["variables"]["a"]["fourState"] = True
        self.assertEqual(admit_target(self.task, **self.scope)["status"], "unsupported")
        self.task["variables"]["a"].pop("fourState")
        self.task["queries"] = ["external(a)"]
        self.assertEqual(admit_target(self.task, **self.scope)["status"], "unsupported")

    def test_scope_and_unknown_bits(self):
        self.task["variables"]["a"] = dict(type="Bits", width=0, declarationRef="D")
        self.assertEqual(admit_target(self.task, **self.scope)["status"], "unknown")
        self.task["variables"]["a"] = dict(type="Bool", declarationRef="D")
        self.assertEqual(admit_target(self.task, **dict(self.scope, active_profile="other"))["status"], "unknown")

    def test_self_claimed_assumption_is_not_authority(self):
        self.task["assumptions"] = [dict(id="A", reviewState="approved", expr="a")]
        result = admit_target(self.task, **self.scope)
        self.assertEqual(result["status"], "unknown")
        self.assertIn("ASSUMPTION_UNAPPROVED", [i["code"] for i in result["issues"]])
