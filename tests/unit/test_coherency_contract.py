"""#376 / docs/52 §9.2 and §9.5 COH-D01..D05. Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import coherency_contract as coh

MODEL = dict(protocolRef="PROTO-X", lineBytes=64, orderingModelRef="ORD-1",
             stateRefs=[dict(id="A", permission="write"), dict(id="B", permission="read"), dict(id="C")],
             invariants=[dict(id="INV-1", kind="single_writer", adopted=True)],
             transitions=[{"from": "A", "on": "snoop", "phase": "req", "to": "B"}])


def codes(findings):
    return [f["code"] for f in findings]


def by_inv(results):
    return {r["invariant"]: r["status"] for r in results}


class Coherency(unittest.TestCase):
    def test_incomplete_agent_inventory_never_passes(self):
        rows = [dict(lineRef="L", agentRef="a", stateRef="A")]
        for inventory in (None, [], ["a", "b"], ["unknown"], ["a", "a"], ["b"]):
            with self.subTest(inventory=inventory):
                result = coh.check_invariants(dict(MODEL, agentRefs=inventory), rows)
                self.assertEqual(result[0]["status"], "unknown")
        self.assertEqual(coh.check_invariants(dict(MODEL, agentRefs=["a"]), rows)[0]["status"], "pass")

    def test_candidate_owner_refs_and_duplicate_observations(self):
        m = dict(MODEL, agentRefs=["a", "b"], invariants=[dict(id="O", kind="single_owner", adopted=True),
                                  dict(id="D", kind="dirty_requires_owner", adopted=True)])
        rows = [dict(lineRef="L", agentRef="a", owner="a", dirty=True),
                dict(lineRef="L", agentRef="b", owner="a", dirty=False)]
        self.assertEqual(by_inv(coh.check_invariants(m, rows)), {"O": "pass", "D": "unknown"})
        rows[1].update(owner="b", dirty=True)
        self.assertEqual(by_inv(coh.check_invariants(m, rows)), {"O": "violation", "D": "unknown"})
        rows[1].update(owner="a")
        self.assertEqual(by_inv(coh.check_invariants(m, rows))["D"], "unknown")
        rows[1].update(dirty="unknown")
        self.assertEqual(by_inv(coh.check_invariants(m, rows))["D"], "unknown")
        writer = dict(lineRef="L", agentRef="a", stateRef="A")
        self.assertEqual(coh.check_invariants(dict(MODEL, agentRefs=["a"]), [writer, writer])[0]["status"], "pass")

    def test_analysis_preserves_iterable_records_across_checks(self):
        row = dict(lineRef="L", agentRef="a", transientRefs=["T"], sharers=[])
        op = dict(kind="snoop", lineRef="L", phase="req", snoopResponse="bad")
        result = coh.analyze(dict(MODEL, transientStates=[], snoopResponses=[]), iter([row]), iter([op]))
        self.assertEqual(codes(result["lineCoherence"]["declarations"]),
                         ["TRANSIENT_UNDEFINED", "SNOOP_RESPONSE_UNDEFINED"])

    def test_model_ok_and_unknowns(self):
        self.assertEqual(codes(coh.check_model(MODEL)), ["PERMISSION_UNKNOWN"])
        self.assertIn("PROTOCOL_UNKNOWN", codes(coh.check_model(dict(MODEL, protocolRef=None))))
        self.assertEqual(codes(coh.check_model(dict(MODEL, lineBytes=48))), ["PERMISSION_UNKNOWN"])
        self.assertIn("BAD_LINE_BYTES", codes(coh.check_model(dict(MODEL, lineBytes=0))))
        self.assertIn("LINE_BYTES_UNKNOWN", codes(coh.check_model(dict(MODEL, lineBytes="unknown"))))
        self.assertIn("BAD_PERMISSION", codes(coh.check_model(dict(MODEL, stateRefs=[dict(id="A", permission="rw")]))))

    def test_d01_double_writer(self):
        rows = [dict(lineRef="L0", agentRef="a0", stateRef="A"), dict(lineRef="L0", agentRef="a1", stateRef="A")]
        self.assertEqual(coh.check_invariants(MODEL, rows)[0]["status"], "violation")
        rows[1]["stateRef"] = "B"
        self.assertEqual(coh.check_invariants(dict(MODEL, agentRefs=["a0", "a1"]), rows)[0]["status"], "pass")
        rows[1]["stateRef"] = "C"
        self.assertEqual(coh.check_invariants(MODEL, rows)[0]["status"], "unknown")

    def test_undeclared_protocol_never_passes_an_invariant(self):
        rows = [dict(lineRef="L0", agentRef="a0", stateRef="A"), dict(lineRef="L0", agentRef="a1", stateRef="B")]
        self.assertEqual(coh.check_invariants(dict(MODEL, agentRefs=["a0", "a1"]), rows)[0]["status"], "pass")
        result = coh.check_invariants(dict(MODEL, protocolRef=None), rows)
        self.assertEqual((result[0]["status"], result[0]["reason"]), ("unknown", "protocol not declared"))

    def test_unadopted_invariant_and_no_data_are_unknown(self):
        m = dict(MODEL, invariants=[dict(id="I", kind="single_writer")])
        rows = [dict(lineRef="L0", agentRef="a0", stateRef="A")]
        self.assertEqual(coh.check_invariants(m, rows)[0]["status"], "unknown")
        self.assertEqual(coh.check_invariants(MODEL, [])[0]["status"], "unknown")

    def test_owner_and_dirty_invariants(self):
        m = dict(MODEL, agentRefs=["a", "b"], invariants=[dict(id="O", kind="single_owner", adopted=True),
                                    dict(id="D", kind="dirty_requires_owner", adopted=True)])
        rows = [dict(lineRef="L", agentRef="a", owner="a", dirty=True), dict(lineRef="L", agentRef="b", owner="b", dirty=False)]
        self.assertEqual(by_inv(coh.check_invariants(m, rows)), {"O": "violation", "D": "unknown"})
        rows = [dict(lineRef="L", agentRef="a", owner=None, dirty=True)]
        self.assertEqual(by_inv(coh.check_invariants(dict(m, agentRefs=["a"]), rows)), {"O": "pass", "D": "unknown"})
        rows = [dict(lineRef="L", agentRef="a", owner=None, dirty=False)]
        self.assertEqual(by_inv(coh.check_invariants(dict(m, agentRefs=["a"]), rows)), {"O": "pass", "D": "unknown"})
        rows = [dict(lineRef="L", agentRef="a", owner="unknown", dirty="unknown")]
        self.assertEqual(by_inv(coh.check_invariants(m, rows)), {"O": "unknown", "D": "unknown"})

    def test_d02_undefined_transition_not_completed(self):
        op = dict(kind="evict", lineRef="L", phase="req", permissionEffects=[], dataSourceRule="x")
        self.assertEqual(coh.check_operation(MODEL, op, "A")[0]["status"], "undefined")
        ok = dict(kind="snoop", lineRef="L", phase="req", permissionEffects=[], dataSourceRule="owner")
        self.assertEqual(coh.check_operation(MODEL, ok, "A"), [])

    def test_d03_dirty_data_source_unknown(self):
        op = dict(kind="snoop", lineRef="L", phase="req", permissionEffects=[])
        self.assertEqual(codes(coh.check_operation(MODEL, op, "A")), ["DATA_SOURCE_UNKNOWN"])

    def test_d04_barrier(self):
        self.assertEqual(coh.check_barrier(dict(kind="full", targets=["L0", "L1"], observationOrder="global")), [])
        self.assertEqual(len(coh.check_barrier(dict(id="B"))), 3)

    def test_d05_different_lines_do_not_conflict(self):
        ops = [dict(kind="write", lineRef="L0", requesterRef="a"), dict(kind="write", lineRef="L1", requesterRef="b")]
        self.assertEqual(coh.same_line_conflicts(ops)["conflicts"], [])
        ops[1]["lineRef"] = "L0"
        self.assertEqual(coh.same_line_conflicts(ops)["conflicts"], [(0, 1)])
        self.assertEqual(coh.same_line_conflicts([dict(kind="write")])["unknownLine"], [0])

    def test_outcomes_not_completed(self):
        lit = dict(allowedOutcomes=["r=1"], forbiddenOutcomes=["r=2", "r=3"])
        self.assertEqual(coh.judge_outcome(lit, "r=1")["status"], "pass")
        self.assertEqual(coh.judge_outcome(lit, "r=2")["status"], "violation")
        self.assertEqual(coh.judge_outcome(lit, "r=0")["status"], "unknown")
        both = dict(allowedOutcomes=["x"], forbiddenOutcomes=["x"])
        self.assertEqual(coh.judge_outcome(both, "x")["status"], "undefined")

    def test_analysis_separated(self):
        res = coh.analyze(MODEL)
        self.assertEqual(set(res), {"lineCoherence", "memoryOrdering"})
        self.assertEqual(res["memoryOrdering"]["status"], "unknown")
        lit = dict(allowedOutcomes=["a"], forbiddenOutcomes=[], barriers=[dict(kind="full")])
        res = coh.analyze(MODEL, litmus=lit, outcomes=["a"])
        self.assertEqual(res["memoryOrdering"]["outcomes"][0]["status"], "unknown")
        self.assertEqual(len(res["memoryOrdering"]["barriers"]), 2)

    def test_transient_declared_by_model(self):
        row = dict(lineRef="L", agentRef="a0", transientRefs=["T1"], sharers=[])
        m = dict(MODEL, transientStates=["T1"])
        self.assertEqual(coh.check_line_declarations(m, [row]), [])
        self.assertEqual(codes(coh.check_line_declarations(dict(m, transientStates=["T2"]), [row])), ["TRANSIENT_UNDEFINED"])
        self.assertEqual(codes(coh.check_line_declarations(MODEL, [row])), ["TRANSIENT_NOT_DECLARED_BY_MODEL"])
        self.assertEqual(codes(coh.check_line_declarations(m, [dict(row, transientRefs="unknown")])), ["TRANSIENT_UNKNOWN"])
        self.assertEqual(coh.check_line_declarations(MODEL, [dict(row, transientRefs=[])]), [])

    def test_sharers_declared_by_model(self):
        row = dict(lineRef="L", agentRef="a0", transientRefs=[], sharers=["a1"])
        m = dict(MODEL, agentRefs=["a0", "a1"])
        self.assertEqual(coh.check_line_declarations(m, [row]), [])
        self.assertEqual(codes(coh.check_line_declarations(dict(m, agentRefs=["a0"]), [row])), ["SHARER_UNDEFINED"])
        self.assertEqual(codes(coh.check_line_declarations(MODEL, [row])), ["SHARER_AGENTS_NOT_DECLARED"])
        self.assertEqual(codes(coh.check_line_declarations(m, [dict(row, sharers="unknown")])), ["SHARERS_UNKNOWN"])

    def test_snoop_response_declared_by_model(self):
        op = dict(kind="snoop", lineRef="L", phase="req", snoopResponse="data")
        m = dict(MODEL, snoopResponses=["data", "ack"])
        self.assertEqual(coh.check_snoop_response(m, op), [])
        self.assertEqual(codes(coh.check_snoop_response(m, dict(op, snoopResponse="nack"))), ["SNOOP_RESPONSE_UNDEFINED"])
        self.assertEqual(codes(coh.check_snoop_response(m, dict(op, snoopResponse=None))), ["SNOOP_RESPONSE_UNKNOWN"])
        self.assertEqual(codes(coh.check_snoop_response(MODEL, op)), ["SNOOP_RESPONSES_NOT_DECLARED"])
        self.assertEqual(coh.check_snoop_response(m, dict(op, kind="write")), [])

    def test_analyze_reports_declarations_in_line_coherence_only(self):
        m = dict(MODEL, snoopResponses=["ack"])
        op = dict(kind="snoop", lineRef="L", phase="req", snoopResponse="x", permissionEffects=[], dataSourceRule="o")
        res = coh.analyze(m, operations=[op])
        self.assertEqual(codes(res["lineCoherence"]["declarations"]), ["SNOOP_RESPONSE_UNDEFINED"])
        self.assertNotIn("declarations", res["memoryOrdering"])


if __name__ == "__main__":
    unittest.main()
