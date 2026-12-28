"""Tests for the 41 section 9.1 FSM data type candidate contract."""
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from model_loader import check_fsm_candidates


def common(rid, kind):
    return {"id": rid, "kind": kind, "snapshotId": "SNAP1", "profileId": "default",
            "instancePath": ["top", "u_ctl"], "sourceAnchors": ["ANC-1"], "approvalState": "draft"}


def state(rid, value, width=2):
    encoding = {"status": "unknown"} if value is None else {"status": "defined", "width": width, "value": str(value)}
    return dict(common(rid, "State"), label=rid.lower(), encoding=encoding, invariants=[])


def transition(rid, src, dst, priority=None):
    pri = {"status": "unknown"} if priority is None else {"status": "defined", "value": priority}
    return dict(common(rid, "Transition"), fromRef=src, toRef=dst, guardRef={"status": "unknown"},
                priority=pri, priorityAnchors=[] if priority is None else ["ANC-2"], actions=[],
                timing={"status": "defined", "kind": "next_cycle"})


def fsm(**over):
    base = dict(common("FSM-A", "Fsm"), stateType="binary", stateRefs=["S-IDLE", "S-RUN"],
                resetRule={"status": "defined", "stateRef": "S-IDLE", "anchors": ["ANC-3"]},
                illegalStatePolicy={"status": "unknown"}, transitionRefs=["T-START", "T-RESET"])
    base.update(over)
    return base


def good():
    return [fsm(), state("S-IDLE", 0), state("S-RUN", 1),
            transition("T-START", "S-IDLE", "S-RUN"), transition("T-RESET", "S-IDLE", "S-IDLE")]


def rules(diags):
    return [d[0] for d in diags]


class FsmContractTest(unittest.TestCase):
    def test_wide_encoding_check_uses_value_bit_length(self):
        records = good()
        records[1]['encoding']['width'] = 10**9
        records[2]['encoding']['width'] = 10**9
        summary, diags = check_fsm_candidates(records)
        self.assertEqual(diags, [])
        self.assertEqual(summary['FSM-A']['initialState'], 'S-IDLE')

    def test_valid_records_leave_unknowns_unresolved(self):
        summary, diags = check_fsm_candidates(good())
        self.assertEqual(diags, [])
        info = summary["FSM-A"]
        self.assertEqual(info["initialState"], "S-IDLE")
        self.assertEqual(info["illegalStatePolicy"], "unknown")
        self.assertEqual(info["outgoingPriority"], {"S-IDLE": "unknown", "S-RUN": "not_needed"})

    def test_reset_unknown_gives_no_initial_state(self):
        records = good()
        records[0]["resetRule"] = {"status": "unknown"}
        summary, diags = check_fsm_candidates(records)
        self.assertEqual(diags, [])
        self.assertIsNone(summary["FSM-A"]["initialState"])

    def test_defined_priorities_are_reported_and_conflicts_found(self):
        records = good()
        records[3] = transition("T-START", "S-IDLE", "S-RUN", 0)
        records[4] = transition("T-RESET", "S-IDLE", "S-IDLE", 1)
        summary, diags = check_fsm_candidates(records)
        self.assertEqual(summary["FSM-A"]["outgoingPriority"]["S-IDLE"], "defined")
        records[4] = transition("T-RESET", "S-IDLE", "S-IDLE", 0)
        summary, diags = check_fsm_candidates(records)
        self.assertEqual(summary["FSM-A"]["outgoingPriority"]["S-IDLE"], "conflict")
        self.assertEqual(rules(diags), ["FSM-PRI"])

    def test_priority_without_anchor_is_rejected(self):
        records = good()
        records[3]["priority"] = {"status": "defined", "value": 0}
        _, diags = check_fsm_candidates(records)
        self.assertEqual(rules(diags), ["FSM-PRI"])

    def test_state_without_path_from_reset_is_reported(self):
        records = good() + [state("S-ISLE", 3)]
        records[0]["stateRefs"] = ["S-IDLE", "S-RUN", "S-ISLE"]
        self.assertEqual(rules(check_fsm_candidates(records)[1]), ["FSM-REACH"])
        records[0]["resetRule"] = {"status": "unknown"}
        self.assertEqual(check_fsm_candidates(records)[1], [])

    def test_duplicate_and_overflowing_encoding(self):
        records = good()
        records[2] = state("S-RUN", 0)
        self.assertEqual(rules(check_fsm_candidates(records)[1]), ["FSM-ENC"])
        records[2] = state("S-RUN", 4)
        self.assertEqual(rules(check_fsm_candidates(records)[1]), ["FSM-ENC"])

    def test_unknown_encodings_are_not_duplicates(self):
        records = good()
        records[1], records[2] = state("S-IDLE", None), state("S-RUN", None)
        self.assertEqual(check_fsm_candidates(records)[1], [])

    def test_onehot_requires_single_bit(self):
        records = good()
        records[0]["stateType"] = "onehot"
        records[1], records[2] = state("S-IDLE", 1), state("S-RUN", 3)
        self.assertEqual(rules(check_fsm_candidates(records)[1]), ["FSM-ENC"])

    def test_dangling_and_wrong_kind_references(self):
        records = good()
        records[0]["stateRefs"] = ["S-IDLE", "S-GONE"]
        self.assertIn("FSM-REF", rules(check_fsm_candidates(records)[1]))
        records = good()
        records[0]["stateRefs"] = ["S-IDLE", "T-START"]
        self.assertIn("FSM-REF", rules(check_fsm_candidates(records)[1]))

    def test_reset_state_must_belong_to_fsm(self):
        records = good()
        records[0]["resetRule"]["stateRef"] = "S-OTHER"
        self.assertEqual(rules(check_fsm_candidates(records)[1]), ["FSM-REF"])

    def test_transition_endpoint_outside_fsm(self):
        records = good()
        records[3]["toRef"] = "S-OTHER"
        self.assertEqual(rules(check_fsm_candidates(records)[1]), ["FSM-REF"])

    def test_illegal_policy_recovery_state(self):
        records = good()
        records[0]["illegalStatePolicy"] = {"status": "defined", "action": "recover_to_state", "anchors": ["ANC-4"]}
        self.assertEqual(rules(check_fsm_candidates(records)[1]), ["FSM-REF"])
        records[0]["illegalStatePolicy"]["stateRef"] = "S-IDLE"
        self.assertEqual(check_fsm_candidates(records)[1], [])

    def test_mixed_snapshot_or_profile_rejected(self):
        for field, value in (("snapshotId", "SNAP2"), ("profileId", "other")):
            records = good()
            records[1][field] = value
            summary, diags = check_fsm_candidates(records)
            self.assertEqual((summary, rules(diags)), ({}, ["SNP-001"]))

    def test_instance_mismatch_rejected(self):
        records = good()
        records[1]["instancePath"] = ["top", "u_other"]
        self.assertEqual(rules(check_fsm_candidates(records)[1]), ["FSM-INST", "FSM-REF"])

    def test_duplicate_id_and_orphans(self):
        records = good() + [copy.deepcopy(good()[1])]
        self.assertEqual(rules(check_fsm_candidates(records)[1]), ["ID-001"])
        records = good() + [state("S-ORPHAN", 3)]
        self.assertEqual(rules(check_fsm_candidates(records)[1]), ["FSM-REF"])

    def test_schema_rejections(self):
        def broken(mutate):
            records = good()
            mutate(records)
            summary, diags = check_fsm_candidates(records)
            self.assertEqual(summary, {})
            self.assertEqual(rules(diags)[0], "FSM-SCH")

        broken(lambda r: r[3].pop("guardRef"))
        broken(lambda r: r[3].update(guardRef=None))
        broken(lambda r: r[1].update(sourceAnchors=[]))
        broken(lambda r: r[1].pop("snapshotId"))
        broken(lambda r: r[0].update(stateType="mystery"))
        broken(lambda r: r[0].update(resetRule={"status": "defined", "stateRef": "S-IDLE"}))
        broken(lambda r: r[1].update(encoding={"status": "defined", "width": 2, "value": "-1"}))
        broken(lambda r: r[1].update(extra=1))
        broken(lambda r: r[0].update(kind="Guard"))
        broken(lambda r: r.append(dict(common("G-START", "Guard"))))

    def test_guard_and_action_references_resolve(self):
        records = good() + [dict(common("G-START", "Guard"), label="start"),
                            dict(common("A-LOAD", "Action"), label="load")]
        records[3] = dict(records[3], guardRef="G-START", actions=["A-LOAD"])
        summary, diags = check_fsm_candidates(records)
        self.assertEqual(diags, [])
        self.assertEqual(summary["FSM-A"]["initialState"], "S-IDLE")

    def test_guard_and_action_references_must_name_their_kind(self):
        records = good() + [dict(common("G-START", "Guard"), label="start")]
        records[3] = dict(records[3], guardRef="S-RUN", actions=["A-MISSING"])
        self.assertEqual(rules(check_fsm_candidates(records)[1]), ["FSM-REF", "FSM-REF"])

    def test_anchor_catalog_resolves_source_anchors(self):
        self.assertEqual(check_fsm_candidates(good(), anchor_ids={"ANC-1", "ANC-2", "ANC-3"})[1], [])
        _, diags = check_fsm_candidates(good(), anchor_ids={"ANC-1"})
        self.assertEqual([(d[0], d[1]) for d in diags], [("FSM-ANCHOR", "FSM-A")])


if __name__ == "__main__":
    unittest.main()
