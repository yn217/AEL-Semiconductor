import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import ai_quality_regression as q


def ev(inputs, obs, **kw):
    return {"domain": "clk", "edge": "rise", "phase": "sample", "inputs": inputs, "observedHandshake": obs, **kw}


def oi(events, **kw):
    base = dict(fixtureId="sync_fifo", sourceDigest="d", profileId="default", initialState={"mode": "reset"},
                events=events, assumptions=[], oracleVersion="v0.34")
    return {**base, **kw}


class SyncFifo(unittest.TestCase):
    def test_write_then_read(self):
        r = q.run_sync_fifo(oi([
            ev({"wr_en": 1, "rd_en": 0, "wr_data": 5}, {"wr_accept": True, "rd_accept": False}),
            ev({"wr_en": 0, "rd_en": 1}, {"wr_accept": False, "rd_accept": True, "rd_data": 5}),
        ]))
        self.assertEqual(q.summarize(r)["overall"], "pass")

    def test_dut_false_accept_fails_and_not_absorbed(self):
        r = q.run_sync_fifo(oi([
            ev({"wr_en": 0, "rd_en": 1}, {"wr_accept": False, "rd_accept": True, "rd_data": 0}),
            ev({"wr_en": 0, "rd_en": 1}, {"wr_accept": False, "rd_accept": False}),
        ]))
        self.assertEqual([x["status"] for x in r], ["pass", "fail", "pass", "pass"])

    def test_full_rejects_write_even_with_read(self):
        init = {"mode": "local", "queue": list(range(32))}
        r = q.run_sync_fifo(oi([ev({"wr_en": 1, "rd_en": 1, "wr_data": 1},
                                   {"wr_accept": False, "rd_accept": True, "rd_data": 0})], initialState=init))
        self.assertEqual(q.summarize(r)["overall"], "pass")

    def test_unobserved_is_unknown(self):
        r = q.run_sync_fifo(oi([ev({"wr_en": 1, "wr_data": 1}, {})]))
        self.assertEqual(q.summarize(r)["overall"], "unknown")

    def test_partial_pass_not_overall(self):
        r = q.run_sync_fifo(oi([ev({"wr_en": 1, "wr_data": 1}, {"wr_accept": True})]))
        self.assertEqual([x["status"] for x in r], ["pass", "unknown"])
        self.assertEqual(q.summarize(r)["overall"], "unknown")

    def test_reset_clears_and_pointers(self):
        r = q.run_sync_fifo(oi([
            ev({"wr_en": 1, "wr_data": 3}, {"wr_accept": True, "rd_accept": False, "wr_ptr": 1, "rd_ptr": 0}),
            ev({"rst": 1}, {"rd_valid": 0, "rd_data": 0, "wr_ptr": 0, "rd_ptr": 0}),
            ev({"rd_en": 1}, {"rd_accept": False, "wr_accept": False}),
        ]))
        self.assertEqual(q.summarize(r)["overall"], "pass")

    def test_local_state_pointer_unknown(self):
        r = q.run_sync_fifo(oi([ev({"wr_en": 1, "wr_data": 3}, {"wr_accept": True, "rd_accept": False, "wr_ptr": 1})],
                               initialState={"mode": "local", "queue": []}))
        self.assertTrue(any(x["status"] == "unknown" for x in r))

    def test_environment_violation_separate_axis(self):
        r = q.run_sync_fifo(oi([ev({"wr_en": 1, "wr_data": 999}, {"wr_accept": True})]))
        s = q.summarize(r)
        self.assertEqual(s["environmentViolations"], 1)
        self.assertNotEqual(s["overall"], "pass")

    def test_invalid_input_profile_and_origin(self):
        self.assertEqual(q.run_sync_fifo({})[0]["reason"], "invalid_input")
        self.assertEqual(q.run_sync_fifo(oi([], profileId="depth64"))[0]["status"], "unknown")
        self.assertEqual(q.run_sync_fifo(oi([], initialState={}))[0]["status"], "unknown")
        bad = q.run_sync_fifo(oi([{"domain": "c"}]))
        self.assertEqual(bad[0]["status"], "unknown")

    def test_unimplemented_ip_not_run(self):
        for f in q.PENDING_FIXTURES + ("zzz",):
            r = q.run_oracle(oi([], fixtureId=f))
            self.assertEqual(q.summarize(r)["overall"], "not_run")


class Mutants(unittest.TestCase):
    ctrl = [q.result("c", "wr_accept", [], 1, 1, "pass", "match", None)]

    def mut(self, **kw):
        base = dict(id="M1", kind="rtl", baseDigest="d", changedLocation="f:1", intendedCheckpoint="wr_accept",
                    compiled=True, results=[q.result("c", "wr_accept", [], 1, 0, "fail", "mismatch", None)])
        return {**base, **kw}

    def test_killed(self):
        self.assertEqual(q.classify_mutant(self.mut(), self.ctrl)["verdict"], "killed")

    def test_compile_failure_not_killed(self):
        self.assertEqual(q.classify_mutant(self.mut(compiled=False), self.ctrl)["verdict"], "compile_error")

    def test_failed_control_invalid(self):
        bad = [q.result("c", "x", [], 1, 0, "fail", "mismatch", None)]
        self.assertEqual(q.classify_mutant(self.mut(), bad)["verdict"], "invalid")

    def test_missing_metadata_and_other_checkpoint(self):
        self.assertEqual(q.classify_mutant(self.mut(baseDigest=""), self.ctrl)["verdict"], "invalid")
        m = self.mut(intendedCheckpoint="rd_data")
        self.assertEqual(q.classify_mutant(m, self.ctrl)["verdict"], "killed_other_checkpoint")

    def test_not_run_and_survived(self):
        nr = [q.result("c", "wr_accept", [], None, None, "not_run", "x", None)]
        self.assertEqual(q.classify_mutant(self.mut(results=nr), self.ctrl)["verdict"], "not_run")
        ok = [q.result("c", "wr_accept", [], 1, 1, "pass", "match", None)]
        self.assertEqual(q.classify_mutant(self.mut(results=ok), self.ctrl)["verdict"], "survived")

    def test_separate_aggregation(self):
        v = [{"verdict": "killed"}, {"verdict": "survived"}]
        a = q.aggregate_mutants(v, ["rtl", "spec"])
        self.assertEqual((a["rtl"]["killed"], a["spec"]["killed"]), (1, 0))

    def test_scenario_candidate(self):
        s = q.scenario_candidate_status({"id": "S1"})
        self.assertEqual((s["gold"], s["executed"]), ("candidate", False))


if __name__ == "__main__":
    unittest.main()
