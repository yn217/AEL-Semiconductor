import unittest

from test_power_contract_model import bundle, fact, ANCHORS, INSTANCES
from sael.core.power_contract import ROLES
from sael.core.power_sequence_records import analyze_power_transition, transition_digest

SCOPE = dict(snapshotId="SNAP1", profileId="PROF1", sourceAnchorRefs=["ANC-PWR-1"])


def inputs():
    records = bundle()
    transition = records[3]
    transition["steps"] = [dict(stepId="ST-%d" % i, action=fact(role), after=["ST-%d" % (i-1)] if i else [])
                           for i, role in enumerate(ROLES)]
    options = dict(snapshot="SNAP1", profile="PROF1", anchor_ids=ANCHORS, instance_ids=INSTANCES,
                   adoption=dict(SCOPE, decision="approved", transitionRef=transition["id"],
                                 recordDigest=transition_digest(transition)),
                   role_bindings={"ST-%d" % i: dict(SCOPE, role=role) for i, role in enumerate(ROLES)},
                   in_flight=[dict(SCOPE, id="TX-1", expect="drain")])
    return records, options


class PowerSequenceRecordsTest(unittest.TestCase):
    def test_unknown_predecessors_do_not_produce_determined_order(self):
        records, options = inputs()
        records[3]["steps"][2]["after"] = dict(status="unknown")
        options["adoption"]["recordDigest"] = transition_digest(records[3])
        result = analyze_power_transition(records, "PT-DOWN", **options)
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["unresolvedOrder"], ["ST-2"])
        self.assertFalse(any(edge["after"] == "ST-2" for edge in result["constraints"]))

    def test_only_explicit_edges_and_separate_evidence(self):
        records, options = inputs()
        options.update(upf=[dict(id="UPF-1", snapshot="SNAP1", profile="PROF1")],
                       measured=[dict(id="RUN-1", snapshot="OLD", profile="PROF1")])
        result = analyze_power_transition(records, "PT-DOWN", **options)
        self.assertEqual(result["status"], "determined")
        self.assertEqual(len(result["constraints"]), len(ROLES) - 1)
        self.assertEqual(result["inFlight"][0]["expect"], "drain")
        self.assertEqual(result["evidence"]["upf"][0]["status"], "current")
        self.assertEqual(result["evidence"]["measured"][0]["status"], "stale")
        self.assertFalse(result["approved"])

    def test_changed_adoption_and_missing_roles_are_unknown(self):
        records, options = inputs()
        records[3]["steps"][0]["action"] = fact("changed")
        self.assertEqual(analyze_power_transition(records, "PT-DOWN", **options)["status"], "unknown")
        options["adoption"]["recordDigest"] = transition_digest(records[3])
        del options["role_bindings"]["ST-0"]
        result = analyze_power_transition(records, "PT-DOWN", **options)
        self.assertEqual(result["status"], "unknown")
        self.assertIn("ST-0", result["unresolvedSteps"])

    def test_cycle_and_foreign_flight_do_not_become_ordered(self):
        records, options = inputs()
        records[3]["steps"][0]["after"] = ["ST-6"]
        result = analyze_power_transition(records, "PT-DOWN", **options)
        self.assertEqual(result["status"], "conflict")
        records, options = inputs()
        options["in_flight"][0]["profileId"] = "OTHER"
        self.assertEqual(analyze_power_transition(records, "PT-DOWN", **options)["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
