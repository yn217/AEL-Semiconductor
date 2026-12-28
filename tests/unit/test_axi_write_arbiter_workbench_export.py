"""Check the AXI trace-to-evidence boundary without a simulator."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_axi_write_arbiter_workbench as export


class AxiWorkbenchExportTest(unittest.TestCase):
    def observations(self):
        edge = export.bench.awa.edge
        aw = dict(id=1, addr=0x1000, len=0)
        other = dict(id=2, addr=0x2000, len=0)
        return [edge(rst_n=0),
                edge(s_awvalid=[1, 1], s_awready=[1, 0], s_aw=[aw, other]),
                edge(m_awvalid=1, m_aw=aw),
                edge(m_awvalid=1, m_aw=aw, m_awready=1)]

    def test_only_observed_patterns_are_reported(self):
        with patch.object(export.bench, "parse_trace", return_value=self.observations()):
            results = export.checkpoint_results("END", "ART-LOG")
        self.assertEqual({r["patternId"] for r in results}, {"VP-AWA-01", "VP-AWA-02"})
        self.assertTrue(all(r["status"] == "pass" and r["artifactId"] == "ART-LOG" for r in results))

    def test_bad_or_incomplete_trace_cannot_publish_pass(self):
        edges = self.observations()
        edges[1]["s_awready"] = [0, 1]
        with patch.object(export.bench, "parse_trace", return_value=edges):
            with self.assertRaisesRegex(ValueError, "Oracle reported"):
                export.checkpoint_results("END", "ART-LOG")
            with self.assertRaisesRegex(ValueError, "Incomplete trace"):
                export.checkpoint_results("TR", "ART-LOG")

    def test_each_scenario_requires_its_own_completion(self):
        runs = [(["sim", "+SCN=both"], "END\n"), (["sim", "+SCN=stall"], "TR incomplete\n")]
        with patch.object(export, "checkpoint_results", return_value=[]):
            with self.assertRaisesRegex(ValueError, "scenario trace"):
                export.scenario_results(runs, "ART-LOG")

    def test_early_w_and_reset_require_observed_ledger_phases(self):
        edge = export.bench.awa.edge
        aw = dict(id=1, addr=0x1000, len=0)
        beat = dict(data=0xB, last=1)
        grant = lambda: edge(s_awvalid=[1, 0], s_awready=[1, 0], s_aw=[aw, None])
        pending = lambda: edge(m_awvalid=1, m_awready=1, m_aw=aw,
                               s_wvalid=[1, 0], s_w=[beat, None])
        write = lambda: edge(s_wvalid=[1, 0], s_wready=[1, 0], s_w=[beat, None],
                             m_wvalid=1, m_wready=1, m_w=beat)
        reset = lambda: edge(rst_n=0)
        traces = [grant(), reset(), grant(), pending(), reset(),
                  grant(), pending(), write(), reset()]
        with patch.object(export.bench, 'parse_trace', return_value=traces):
            results = export.checkpoint_results('END', 'ART-LOG')
        self.assertTrue({'VP-AWA-03', 'VP-AWA-08'} <= {r['patternId'] for r in results})
        with patch.object(export.bench, 'parse_trace', return_value=traces[:5]):
            results = export.checkpoint_results('END', 'ART-LOG')
        self.assertNotIn('VP-AWA-08', {r['patternId'] for r in results})

    def test_scenario_results_merge_without_duplicate_checkpoints(self):
        runs = [(["sim", "+SCN=both"], "END\n"), (["sim", "+SCN=stall"], "END\n")]
        with patch.object(export.bench, "parse_trace", return_value=self.observations()):
            results = export.scenario_results(runs, "ART-LOG")
        self.assertEqual(len(results), 2)
        self.assertTrue(all("+SCN=both" in r["reason"] and "+SCN=stall" in r["reason"] for r in results))


if __name__ == "__main__":
    unittest.main()
