from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import uvm_environment as env

S = lambda n: dict(startLine=n, startColumn=1, endLine=n, endColumn=2)
ITEMS = [
    dict(kind="class", name="drv", scope="p", role="uvm_driver", span=S(1)),
    dict(kind="call", name="seq_item_port.get_next_item", scope="p.drv.run_phase", category="sequence", span=S(2)),
    dict(kind="call", name="seq_item_port.item_done", scope="p.drv.run_phase", category="sequence", span=S(3)),
    dict(kind="class", name="mon", scope="p", role="uvm_monitor", span=S(4)),
    dict(kind="call", name="ap.write", scope="p.mon.run_phase", category="analysis", span=S(5)),
    dict(kind="class", name="sb", scope="p", role="uvm_scoreboard", span=S(6)),
    dict(kind="function", name="compare_data", scope="p.sb", span=S(7)),
    dict(kind="function", name="run_x", scope="p.sb", span=S(8)),
    dict(kind="class", name="seq", scope="p", role="uvm_sequence", span=S(9)),
    dict(kind="call", name="start_item", scope="p.seq.body", category="sequence", span=S(10)),
    dict(kind="call", name="uvm_config_db#(int)::set", scope="p.drv.build_phase", category="config", span=S(11)),
    dict(kind="covergroup", name="cg", scope="p", span=S(12)),
]
RUN = dict(runId="r1", profile="A", handshakes=[dict(driver="p.drv", cycles=[3, 4])],
           samples=[dict(monitor="p.mon", sampleEvent="posedge clk")], activeModes={"env.a0": "active"},
           factoryOverrides=[dict(requested="drv", replacement="drv2")],
           scoreboards={"p.sb": dict(compareFunction="compare_data", expectedGeneration="model.predict")})


class Tests(unittest.TestCase):
    def test_role_traces(self):
        t = env.build_traces(ITEMS, "A")["traces"]
        self.assertEqual(set(t), set(env.ROLES))
        for r in env.ROLES:
            self.assertTrue(t[r], r)
        self.assertEqual(t["observe"][0]["scope"], "p.mon.run_phase")

    def test_static_checkpoints_not_confirmed(self):
        cps = {c["checkpoint"] + c["component"]: c for c in env.build_checkpoints(ITEMS, "A")["checkpoints"]}
        self.assertEqual(cps["driver_handshakep.drv"]["status"], "unverified")
        self.assertEqual(cps["monitor_samplep.mon"]["status"], "unknown")
        self.assertEqual(cps["scoreboard_comparep.sb"]["status"], "candidate")
        self.assertEqual(cps["scoreboard_expectedp.sb"]["status"], "unknown")

    def test_run_evidence(self):
        cps = {c["checkpoint"]: c for c in env.build_checkpoints(ITEMS, "A", RUN)["checkpoints"]}
        self.assertTrue(all(c["status"] == "observed" for c in cps.values()))
        self.assertEqual(cps["monitor_sample"]["sampleTime"], "posedge clk")

    def test_profile_mismatch_ignored(self):
        res = env.build_checkpoints(ITEMS, "B", RUN)
        self.assertEqual(res["diagnostics"][0]["code"], "profile_mismatch")
        self.assertTrue(all(c["status"] != "observed" for c in res["checkpoints"]))
        self.assertEqual(env.configuration("B", RUN)["activeMode"]["status"], "unknown")
        self.assertEqual(env.configuration(None, RUN)["diagnostics"][0]["code"], "profile_mismatch")

    def test_configuration(self):
        self.assertEqual(env.configuration("A")["factoryOverrides"]["status"], "unknown")
        c = env.configuration("A", RUN)
        self.assertEqual(c["factoryOverrides"][0]["replacement"], "drv2")
        c = env.configuration("A", dict(runId="r2", profile="A"))
        self.assertEqual(c["activeMode"]["status"], "unknown")
        self.assertEqual(env.configuration("A", dict(profile="A"))["diagnostics"][0]["code"], "run_without_id")

    def test_sequence_name_insufficient(self):
        cps = env.build_checkpoints(ITEMS, "A")["checkpoints"]
        self.assertEqual(env.link_pattern(dict(sequenceName="seq"), cps)["status"], "unknown")
        p = dict(sequenceName="seq", requiredCheckpoints=["driver_handshake"])
        self.assertEqual(env.link_pattern(p, cps)["status"], "unverified")
        self.assertEqual(env.link_pattern(p, env.build_checkpoints(ITEMS, "A", RUN)["checkpoints"])["status"], "observed")
        self.assertEqual(env.link_pattern(dict(requiredCheckpoints=["nope"]), cps)["status"], "unknown")

    def test_empty(self):
        self.assertEqual(env.build_checkpoints([], "A")["checkpoints"], [])


if __name__ == "__main__":
    unittest.main()
