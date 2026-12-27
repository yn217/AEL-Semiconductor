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


if __name__ == "__main__":
    unittest.main()
