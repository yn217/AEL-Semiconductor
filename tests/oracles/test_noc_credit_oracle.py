"""NoC credit independent oracle (REM-050): trace checker, fault detection and directed ledger cases.

Runs without a simulator. The traces come from a Python stand-in (ReferenceModel), not the RTL, so this
shows the oracle accepts a spec-conforming trace and rejects injected faults. Checking RTL traces
against the oracle is not covered here.
"""
from pathlib import Path
import importlib.util
import unittest

PATH = Path(__file__).resolve().parents[2] / "examples/noc_credit/verif/noc_credit_oracle.py"
spec = importlib.util.spec_from_file_location("noc_credit_oracle", PATH)
orc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(orc)

FAULTS = ("no_credit_gate", "owner_ignores_credit", "pending_switch", "owner_leaks",
          "rr_stuck", "release_on_tail_valid", "return_vc_swap")
SEEDS = range(1, 21)


def rec(**kw):
    base = dict(rst_n=1, in_valid=[0, 0], in_ready=[1, 1], in_vc=[0, 0], in_type=[0, 0], in_data=[0, 0],
                out_valid=0, out_ready=0, out_vc=0, out_type=0, out_data=0,
                credit_return=[0, 0], credit_violation=[0, 0])
    base.update(kw)
    return base


def push(i, vc, typ, data):
    iv, ivc, ity, ida = [0, 0], [0, 0], [0, 0], [0, 0]
    iv[i], ivc[i], ity[i], ida[i] = 1, vc, typ, data
    return dict(in_valid=iv, in_vc=ivc, in_type=ity, in_data=ida)


class OracleTest(unittest.TestCase):
    def test_credit_boundary_matrix_isolated_per_vc(self):
        # Independent arithmetic over the specified pre-edge credit table.
        for vc in range(2):
            for pre in range(5):
                for send in range(2):
                    for returned in range(2):
                        if send and pre == 0:
                            continue  # forbidden send is tested separately
                        with self.subTest(vc=vc, pre=pre, send=send, returned=returned):
                            o = orc.Oracle()
                            o.credit[vc] = pre
                            o.credit[1-vc] = 2
                            if send:
                                o.step(rec(**push(0, vc, orc.SINGLE, 42)))
                            returns = [0, 0]
                            returns[vc] = returned
                            returns[1-vc] = 1
                            invalid = returned and not send and pre == 4
                            flags = [0, 0]
                            flags[vc] = int(invalid)
                            o.step(rec(out_valid=send, out_ready=send, out_vc=vc,
                                       out_type=orc.SINGLE, out_data=42,
                                       credit_return=returns, credit_violation=flags))
                            self.assertEqual(o.errors, [])
                            self.assertEqual(o.credit[vc], pre if invalid else pre - send + returned)
                            self.assertEqual(o.credit[1-vc], 3)

    def test_orphan_body_and_tail_are_environment_violations_until_reset(self):
        for typ in (orc.BODY, orc.TAIL):
            with self.subTest(typ=typ):
                o = orc.Oracle()
                o.step(rec(**push(1, 1, typ, 7)))
                self.assertEqual(o.packet_env_violations, [(1, 3, typ)])
                o.step(rec(out_valid=1, out_ready=1, out_vc=1, out_type=typ, out_data=7))
                self.assertEqual(o.errors, [])
                o.step(rec(rst_n=0))
                o.step(rec(**push(0, 0, orc.SINGLE, 8)))
                o.step(rec(out_valid=1, out_ready=1, out_vc=0, out_type=orc.SINGLE, out_data=8))
                self.assertEqual(o.errors, [])
                self.assertEqual(o.accepted, 1)

    def test_conforming_traces_pass(self):
        total = 0
        for seed in SEEDS:
            o = orc.check(orc.random_trace(seed, resets=(200,)))
            self.assertEqual(o.errors, [], (seed, o.errors[:3]))
            self.assertEqual(o.env_violations, [])
            total += o.accepted
        self.assertGreater(total, 400)

    def test_credit_exhaustion_is_exercised(self):
        o = orc.check(orc.random_trace(3, ret_prob=0.05, ready_prob=0.9))
        self.assertEqual(o.errors, [])
        self.assertLessEqual(o.credit[0] + o.credit[1], 8)

    def test_each_fault_is_detected(self):
        for fault in FAULTS:
            hits = sum(1 for seed in SEEDS
                       if orc.check(orc.random_trace(seed, fault=fault, ret_prob=0.15)).errors)
            self.assertGreater(hits, 0, "fault not detected: " + fault)

    def test_send_without_credit_is_flagged(self):
        o = orc.Oracle(credits=1)
        o.step(rec(**push(0, 0, orc.SINGLE, 1)))
        o.step(rec(**push(0, 0, orc.SINGLE, 2)))
        o.step(rec(out_valid=1, out_ready=1, out_vc=0, out_type=orc.SINGLE, out_data=1))
        self.assertEqual(o.errors, [])
        o.step(rec(out_valid=1, out_ready=1, out_vc=0, out_type=orc.SINGLE, out_data=2))
        self.assertTrue(any(e[1] == "REQ-NOC-002" for e in o.errors), o.errors)

    def test_missing_violation_flag_is_detected(self):
        for fault, expect_clean in ((None, True), ("no_violation_flag", False)):
            model = orc.ReferenceModel(fault)
            o = orc.Oracle()
            z = [0, 0]
            model.cycle(0, z, z, z, z, 0, z)
            o.step(rec(rst_n=0))
            r = model.cycle(1, z, z, z, z, 0, [1, 0])
            o.step(r)
            self.assertEqual(o.env_violations, [(2, 0)])
            self.assertEqual(not o.errors, expect_clean, (fault, o.errors))

    def test_same_edge_return_at_zero_credit_not_usable(self):
        o = orc.Oracle(credits=1)
        o.step(rec(**push(0, 0, orc.SINGLE, 1)))
        o.step(rec(**push(0, 0, orc.SINGLE, 2)))
        o.step(rec(out_valid=1, out_ready=1, out_vc=0, out_type=orc.SINGLE, out_data=1))
        self.assertEqual(o.credit[0], 0)
        o.step(rec(out_valid=1, out_ready=0, out_vc=0, out_type=orc.SINGLE, out_data=2, credit_return=[1, 0]))
        self.assertTrue(any("without pre-edge credit" in e[2] for e in o.errors))

    def test_send_and_return_same_vc_keeps_credit_and_other_vc_separate(self):
        o = orc.Oracle()
        o.step(rec(**push(0, 0, orc.SINGLE, 1)))
        o.step(rec(**push(0, 1, orc.SINGLE, 2)))
        o.step(rec(out_valid=1, out_ready=1, out_vc=0, out_type=orc.SINGLE, out_data=1))
        self.assertEqual(o.credit, [3, 4])
        o.step(rec(out_valid=1, out_ready=1, out_vc=1, out_type=orc.SINGLE, out_data=2, credit_return=[1, 1]))
        self.assertEqual(o.credit, [4, 4])
        self.assertEqual(o.errors, [])

    def test_illegal_return_is_recorded_and_must_be_flagged(self):
        o = orc.Oracle()
        o.step(rec(credit_return=[0, 1], credit_violation=[0, 1]))
        self.assertEqual(o.env_violations, [(1, 1)])
        self.assertEqual(o.errors, [])
        self.assertEqual(o.credit, [4, 4])
        o.step(rec(credit_return=[1, 0], credit_violation=[0, 0]))
        self.assertTrue(o.errors)

    def test_halted_vc_is_unknown_until_reset(self):
        o = orc.Oracle()
        o.step(rec(credit_return=[0, 1], credit_violation=[0, 1]))
        o.step(rec(credit_return=[0, 1], credit_violation=[0, 0]))
        self.assertEqual(o.errors, [])
        self.assertEqual(o.unknown, [(2, 1)])
        self.assertEqual(o.credit, [4, 4])
        o.step(rec(rst_n=0))
        o.step(rec(credit_return=[0, 1], credit_violation=[0, 0]))
        self.assertTrue(any(e[1] == "REQ-NOC-002" for e in o.errors), o.errors)

    def test_checking_resumes_after_reset_with_correct_flag(self):
        o = orc.Oracle()
        o.step(rec(credit_return=[0, 1], credit_violation=[0, 1]))
        o.step(rec(rst_n=0))
        o.step(rec(credit_return=[0, 1], credit_violation=[0, 1]))
        self.assertEqual(o.env_violations, [(1, 1), (3, 1)])
        self.assertEqual(o.errors, [])

    def test_owner_held_until_tail_accepted(self):
        o = orc.Oracle()
        for t, d in ((orc.HEAD, 1), (orc.TAIL, 2)):
            o.step(rec(**push(0, 0, t, d)))
        o.step(rec(**push(1, 0, orc.SINGLE, 3)))
        o.step(rec(out_valid=1, out_ready=1, out_vc=0, out_type=orc.HEAD, out_data=1))
        o.step(rec(out_valid=1, out_ready=1, out_vc=0, out_type=orc.SINGLE, out_data=3))
        self.assertTrue(any(e[1] == "REQ-NOC-004" for e in o.errors), o.errors)

    def test_other_vc_return_does_not_release_stalled_tail(self):
        o = orc.Oracle()
        # Create an outstanding VC1 credit before starting a VC0 packet.
        o.step(rec(**push(1, 1, orc.SINGLE, 10)))
        o.step(rec(out_valid=1, out_ready=1, out_vc=1, out_type=orc.SINGLE, out_data=10))
        o.step(rec(**push(0, 0, orc.HEAD, 20)))
        o.step(rec(**push(0, 0, orc.TAIL, 21)))
        o.step(rec(**push(1, 1, orc.SINGLE, 30)))
        o.step(rec(out_valid=1, out_ready=1, out_vc=0, out_type=orc.HEAD, out_data=20))
        o.step(rec(out_valid=1, out_ready=0, out_vc=0, out_type=orc.TAIL, out_data=21,
                   credit_return=[0, 1]))
        self.assertEqual(o.owner, 0)
        self.assertEqual(o.credit, [3, 4])
        self.assertEqual(o.errors, [])
        # A switch after the unrelated return is both a hold violation and
        # interleaving while the tail has not been accepted.
        o.step(rec(out_valid=1, out_ready=1, out_vc=1, out_type=orc.SINGLE, out_data=30))
        self.assertTrue(any(e[1] == "REQ-NOC-004" for e in o.errors), o.errors)

    def test_other_vc_return_then_tail_accept_allows_next_packet(self):
        o = orc.Oracle()
        o.step(rec(**push(1, 1, orc.SINGLE, 10)))
        o.step(rec(out_valid=1, out_ready=1, out_vc=1, out_type=orc.SINGLE, out_data=10))
        o.step(rec(**push(0, 0, orc.HEAD, 20)))
        o.step(rec(**push(0, 0, orc.TAIL, 21)))
        o.step(rec(**push(1, 1, orc.SINGLE, 30)))
        o.step(rec(out_valid=1, out_ready=1, out_vc=0, out_type=orc.HEAD, out_data=20))
        o.step(rec(out_valid=1, out_ready=0, out_vc=0, out_type=orc.TAIL, out_data=21,
                   credit_return=[0, 1]))
        o.step(rec(out_valid=1, out_ready=1, out_vc=0, out_type=orc.TAIL, out_data=21))
        self.assertIsNone(o.owner)
        o.step(rec(out_valid=1, out_ready=1, out_vc=1, out_type=orc.SINGLE, out_data=30))
        self.assertEqual(o.errors, [])


REF_PATH = Path(__file__).resolve().parents[2] / "tests/reference/noc_credit_oracle.py"
ref_spec = importlib.util.spec_from_file_location("noc_credit_reference", REF_PATH)
ref = importlib.util.module_from_spec(ref_spec)
ref_spec.loader.exec_module(ref)
C, SINGLE = ref.C, ref.SINGLE


class ReferenceOracleContractTest(unittest.TestCase):
    def test_illegal_zero_credit_send_does_not_poison_other_vc(self):
        case = dict(id='zero-send', reqs=['REQ-NOC-002'], events=ref._exhaust() + [
            ref.edge([0, C], accept=ref.acc(0, SINGLE), offered=[0], ret=[1, 0]),
            ref.edge([0, C - 1], accept=ref.acc(1, SINGLE), offered=[1]),
            ref.edge([C, C], rst_n=0)])
        results, _ = ref.run(case)
        statuses = {(r['eventRef'], r['checkpointId']): r['status'] for r in results}
        self.assertEqual(statuses[('zero-send#5', 'send_credit')], 'fail')
        self.assertEqual(statuses[('zero-send#6', 'credit_post_vc0')], 'unknown')
        self.assertEqual(statuses[('zero-send#6', 'credit_post_vc1')], 'pass')
        self.assertEqual(statuses[('zero-send#7', 'reset_credit')], 'pass')

    def test_result_records_follow_contract_section_2(self):
        required = {"caseId", "checkpointId", "requirementRefs", "expected", "actual", "status",
                    "reason", "eventRef", "sourceDigest", "profileId"}
        for case in ref.CASES:
            results, _ = ref.run(case)
            self.assertTrue(results, case["id"])
            for r in results:
                with self.subTest(case=case["id"], checkpoint=r.get("checkpointId")):
                    self.assertEqual(set(r), required)
                    self.assertIn(r["status"], ref.STATUSES)
                    self.assertEqual(r["caseId"], case["id"])
                    self.assertEqual(r["requirementRefs"], case["reqs"])
                    self.assertEqual(r["sourceDigest"], ref.SOURCE_DIGEST)

    def test_halted_vc_reports_unknown_not_pass_or_crash(self):
        case = ref._case("VP-NOC-11")
        case = dict(case, events=case["events"] + [
            ref.edge([C - 1, C], accept=ref.acc(0, SINGLE), offered=[0]),
            ref.edge([C - 1, C], ret=[1, 0], viol=(1, 0))])
        results, env = ref.run(case)
        self.assertEqual(env, [(1, "return at full credit on VC0")])
        self.assertEqual([r["status"] for r in results if r["status"] == "fail"], [])
        halted = [r for r in results if r["checkpointId"].startswith("credit_post_vc0")
                  and r["eventRef"].endswith("#2")]
        self.assertEqual([r["status"] for r in halted], ["unknown"])
        self.assertEqual([r["status"] for r in results if r["checkpointId"] == "send_credit"
                          and r["eventRef"].endswith("#2")], ["unknown"])

    def test_halted_vc_with_clean_flag_is_not_reported_as_pass(self):
        case = ref._case("VP-NOC-11")
        case = dict(case, events=case["events"] + [ref.edge([C, C], ret=[1, 0], viol=(0, 0))])
        results, _ = ref.run(case)
        last = [r for r in results if r["eventRef"].endswith("#2")]
        self.assertTrue(all(r["status"] != "pass" for r in last if r["checkpointId"].startswith(("credit_post_vc0", "violation_vc0"))))


if __name__ == "__main__":
    unittest.main()
