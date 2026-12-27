"""Static checks for the AXI write arbiter fixture project and SVA (REM-037).

Does not run any simulator; the SVA is verified only for structure here.
"""
from pathlib import Path
import json
import re
import unittest

BASE = Path(__file__).resolve().parents[2] / "examples/axi_write_arbiter"


class AxiWriteArbiterProjectTest(unittest.TestCase):
    def test_project_sources_exist(self):
        project = json.loads((BASE / "sael.project.yaml").read_text(encoding="utf8"))
        for source in project["profiles"][0]["orderedSources"]:
            self.assertTrue((BASE / source).is_file(), source)

    def test_sva_covers_spec_requirements(self):
        sva = (BASE / "verif/axi_write_arbiter_sva.sv").read_text(encoding="utf8")
        spec = (BASE / "specs/axi_write_arbiter.md").read_text(encoding="utf8")
        spec_ids = set(re.findall(r"REQ-AWA-\d{3}|VP-AWA-\d{2}", spec))
        cited = set(re.findall(r"REQ-AWA-\d{3}|VP-AWA-\d{2}", sva))
        self.assertTrue(cited <= spec_ids, cited - spec_ids)
        self.assertGreaterEqual(len(re.findall(r"\bassert property\b", sva)), 8)
        self.assertNotRegex(sva, r"\bdut\.|\bstate\b")

    def test_sva_binds_to_rtl_module(self):
        sva = (BASE / "verif/axi_write_arbiter_sva.sv").read_text(encoding="utf8")
        rtl = (BASE / "rtl/axi_write_arbiter.sv").read_text(encoding="utf8")
        self.assertIn("bind axi_write_arbiter", sva)
        for port in re.findall(r"^\s*input logic(?: \[[^\]]+\])? ([\w, ]+);", sva, re.M):
            for name in port.split(","):
                self.assertRegex(rtl, rf"\b{name.strip()}\b")


if __name__ == "__main__":
    unittest.main()
