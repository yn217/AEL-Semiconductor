"""#352 power combinations, scoped obligations and bounded exploration."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.analysis.power_interaction_registration import plan_power_scope


def contract():
    return dict(snapshot="S1", profile="P1",
                states=[dict(id="ON", kind="on"), dict(id="OFF", kind="off"), dict(id="RET", kind="retention")],
                transitions=[{"id": "DOWN", "from": "ON", "to": "OFF"},
                             {"id": "WAKE", "from": "OFF", "to": "ON"}],
                retentions=[dict(id="R1", saveEvent="save", restoreEvent="restore")],
                isolations=[dict(id="ISO", outputRefs=["out"])],
                domains=[dict(id="PD", stateRefs=["ON", "OFF", "RET"], transitionRefs=["DOWN", "WAKE"],
                              retentionRefs=["R1"], isolationRefs=["ISO"],
                              operations=dict(requests=["req"], wake=["wake"], reset=["reset"],
                                              write=["write"], accept=["accept"]))])


def plan(c=None, **kwargs):
    return plan_power_scope("T1", c or contract(), spec_version="V1", **kwargs)


class PowerRegistrationTests(unittest.TestCase):
    def test_states_and_interactions_are_registered_without_verification(self):
        result = plan(page_size=2)
        self.assertEqual({c["kind"] for c in result["candidates"] if c["category"] == "state"},
                         {"on", "off", "retention", "transition"})
        self.assertEqual({c["category"] for c in result["interactions"]},
                         {"request_x_power_down", "wake_x_reset", "save_x_write", "restore_x_accept",
                          "isolation_x_boundary_output"})
        self.assertTrue(all(not r["behaviorVerified"] for r in result["rows"]))
        self.assertFalse(result["cursor"]["exhausted"])

    def test_missing_is_unknown_and_exclusion_requires_current_basis(self):
        c = contract()
        c["domains"][0]["operations"]["write"] = []
        c["exclusions"] = [dict(domainId="PD", category="save_x_write", reason="no writes", anchorRefs=["A1"],
                                snapshot="S0", profile="P1", specVersion="V1")]
        result = plan(c)
        self.assertEqual(result["rejected"][0]["reason"], "exclusion_scope_mismatch")
        self.assertTrue(any(r["category"] == "save_x_write" and r["explorationState"] == "unknown" for r in result["rows"]))
        c["exclusions"][0]["snapshot"] = "S1"
        result = plan(c)
        self.assertFalse(any(r["category"] == "save_x_write" for r in result["rows"]))
        self.assertTrue(any(r["category"] == "save_x_write" and r["status"] == "not_applicable"
                            for r in result["candidates"]))
        del c["domains"][0]["operations"]["write"]
        self.assertTrue(any(r["category"] == "save_x_write" for r in plan(c)["rows"]))

    def test_obligation_and_exploration_scopes_are_independent(self):
        cid = "PWRX:PD:wake_x_reset:wake|reset"
        ob = dict(id="OB1", kind="VerificationObligation", profileId="P1", snapshotId="S1")
        result = plan(obligations=[ob], links={cid: ["OB1"]})
        row = next(r for r in result["rows"] if r["candidateId"] == cid)
        self.assertEqual((row["obligationRefs"], row["explorationState"]), (["OB1"], "unexplored"))
        stale = plan(obligations=[dict(ob, snapshotId="S0")], links={cid: ["OB1"]})
        self.assertEqual(stale["obligationMapping"]["counts"]["mapped"], 0)
        self.assertEqual(stale["rejected"][0]["reason"], "obligation_scope_mismatch")
        c = contract()
        c["explored"] = {cid: dict(snapshot="S1", profile="P1", specVersion="V0", evidenceRef="E1")}
        self.assertEqual(next(r for r in plan(c)["rows"] if r["candidateId"] == cid)["explorationState"], "stale")
        c["explored"][cid]["specVersion"] = "V1"
        self.assertNotIn(cid, plan(c)["registrations"])
        c["explored"]["ghost"] = dict(snapshot="S1", profile="P1", specVersion="V1", evidenceRef="E2")
        with self.assertRaises(ValueError):
            plan(c)

    def test_cursor_rejects_changed_contract(self):
        first = plan(page_size=2)
        second = plan(page_size=2, cursor=first["cursor"])
        self.assertEqual(second["queue"][0]["ordinal"], "2")
        c = contract()
        c["domains"][0]["operations"]["wake"] = ["wake2"]
        with self.assertRaises(ValueError):
            plan(c, cursor=first["cursor"])
