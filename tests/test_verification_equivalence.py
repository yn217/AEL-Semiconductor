from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification_equivalence import normalize_signature, compare_exact, run_oracle, validate_oracle_input


def base():
    return dict(profileId="P1", scopeRef="SCOPE", preconditionRefs=["C1", "C2"],
                stimulusSequence=[dict(id="S0", type="write", value=1), dict(id="S1", type="read", value=0)],
                temporalRelations=[dict(kind="same_edge", **{"from": "S0", "to": "S1"})],
                resourceRelations=[], expectedChecks=[dict(id="E1", stepRef="S1", text="full  is\n1")],
                obligationRefs=["O1"], semanticVersion="1")


class EquivalenceTest(unittest.TestCase):
    def test_ids_do_not_matter(self):
        b = base()
        b["stimulusSequence"][0]["id"], b["stimulusSequence"][1]["id"] = "X", "Y"
        b["temporalRelations"][0].update({"from": "X", "to": "Y"})
        b["expectedChecks"][0].update(id="Z", stepRef="Y")
        self.assertEqual(compare_exact(base(), b)["result"], "exact")

    def test_same_edge_symmetric_but_before_directed(self):
        b = base()
        b["temporalRelations"][0].update({"from": "S1", "to": "S0"})
        self.assertEqual(compare_exact(base(), b)["result"], "exact")
        a = base()
        a["temporalRelations"][0]["kind"] = "before"
        b["temporalRelations"][0]["kind"] = "before"
        r = compare_exact(a, b)
        self.assertEqual((r["result"], r["differingFields"]), ("not_exact", ["temporalRelations"]))

    def test_ordered_arrays_not_sorted(self):
        b = base()
        b["stimulusSequence"].reverse()
        self.assertEqual(compare_exact(base(), b)["result"], "not_exact")
        c = base()
        c["preconditionRefs"].reverse()
        self.assertEqual(compare_exact(base(), c)["differingFields"], ["preconditionRefs"])

    def test_values_profile_version_differ(self):
        for field, value in (("profileId", "P2"), ("semanticVersion", "2"), ("scopeRef", "S2")):
            b = base()
            b[field] = value
            self.assertEqual(compare_exact(base(), b)["differingFields"], [field])
        b = base()
        b["stimulusSequence"][0]["value"] = 2
        self.assertEqual(compare_exact(base(), b)["result"], "not_exact")

    def test_whitespace_only_for_search(self):
        b = base()
        b["expectedChecks"][0]["text"] = "full is 1"
        self.assertEqual(compare_exact(base(), b)["result"], "not_exact")
        x, y = normalize_signature(base()), normalize_signature(b)
        self.assertEqual(x["searchKey"], y["searchKey"])
        self.assertNotEqual(x["digest"], y["digest"])

    def test_missing_or_invalid_is_unknown(self):
        b = base()
        del b["profileId"]
        self.assertEqual(compare_exact(base(), b)["result"], "unknown")
        c = base()
        c["obligationRefs"] = "O1"
        self.assertEqual(normalize_signature(c)["status"], "unknown")
        d = base()
        d["extra"] = 1
        self.assertEqual(normalize_signature(d)["status"], "unknown")
        self.assertEqual(normalize_signature(None)["status"], "unknown")
        e = base()
        e["stimulusSequence"][0]["value"] = float("nan")
        self.assertEqual(normalize_signature(e)["status"], "unknown")

    def test_input_not_mutated(self):
        a = base()
        copy = deepcopy(a)
        normalize_signature(a)
        self.assertEqual(a, copy)


def oin(events, **kw):
    d = dict(fixtureId="sync_fifo", sourceDigest="d", profileId="default", initialState="reset",
             events=events, assumptions=[], oracleVersion="0")
    d.update(kw)
    return d


def ev(inputs, obs, phase="sample"):
    return dict(domain="clk", edge="rise", phase=phase, inputs=inputs, observedHandshake=obs)


class OracleTest(unittest.TestCase):
    def test_normal_write_then_read(self):
        r = run_oracle(oin([ev(dict(write=True, wdata=7), dict(write_accepted=True, read_accepted=False)),
                            ev(dict(read=True), dict(write_accepted=False, read_accepted=True, rd_data=7))]))
        self.assertEqual(r["status"], "pass")

    def test_dut_false_accept_fails(self):
        r = run_oracle(oin([ev(dict(read=True), dict(write_accepted=False, read_accepted=True, rd_data=0))]))
        self.assertEqual(r["status"], "fail")

    def test_ledger_ignores_observed_acceptance(self):
        r = run_oracle(oin([ev(dict(write=True, wdata=1), dict(write_accepted=False, read_accepted=False)),
                            ev(dict(read=True), dict(write_accepted=False, read_accepted=False, rd_data=1))]))
        self.assertEqual([x["status"] for x in r["results"]], ["fail", "fail"])

    def test_full_rejects_write(self):
        r = run_oracle(oin([ev(dict(write=True, wdata=1), dict(write_accepted=False, read_accepted=False))],
                           initialState=dict(queue=list(range(32)))))
        self.assertEqual(r["status"], "pass")

    def test_simultaneous_full_write_read_uses_pre_state(self):
        r = run_oracle(oin([ev(dict(write=True, read=True, wdata=1),
                               dict(write_accepted=False, read_accepted=True, rd_data=0))],
                           initialState=dict(queue=list(range(32)))))
        self.assertEqual(r["status"], "pass")

    def test_unobserved_is_unknown_not_pass(self):
        r = run_oracle(oin([ev(dict(write=True, wdata=1), dict(write_accepted=True))]))
        self.assertEqual(r["status"], "unknown")

    def test_partial_pass_not_promoted(self):
        r = run_oracle(oin([ev(dict(reset=True), dict(rd_valid=0, rd_data=0, count=0)),
                            ev(dict(write=True, wdata=1), dict(write_accepted=False, read_accepted=False))]))
        self.assertEqual(r["results"][0]["status"], "pass")
        self.assertEqual(r["status"], "fail")

    def test_other_profile_and_ips_unknown(self):
        self.assertEqual(run_oracle(oin([], profileId="x"))["status"], "unknown")
        self.assertEqual(run_oracle(oin([], fixtureId="noc"))["status"], "unknown")
        self.assertEqual(run_oracle(oin([], fixtureId="zzz"))["status"], "unknown")
        self.assertEqual(run_oracle(oin([], initialState="weird"))["status"], "unknown")

    def test_invalid_input(self):
        self.assertTrue(validate_oracle_input(None))
        self.assertTrue(validate_oracle_input(oin([dict(domain="c")])))
        self.assertEqual(run_oracle(oin([]))["status"], "unknown")

    def test_non_boolean_input_is_environment_violation(self):
        r = run_oracle(oin([ev(dict(write="yes"), {})]))
        self.assertTrue(r["results"][0]["environmentViolation"])
        self.assertEqual(r["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
