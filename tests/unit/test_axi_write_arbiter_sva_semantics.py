"""Elaborate the actual AXI fixture and bound assertions when pyslang is available."""
from pathlib import Path
import unittest

try:
    import pyslang
    from pyslang import ast, syntax
except ImportError:
    pyslang = None

ROOT = Path(__file__).resolve().parents[2]
RTL = ROOT / "examples/axi_write_arbiter/rtl/axi_write_arbiter.sv"
SVA = ROOT / "examples/axi_write_arbiter/verif/axi_write_arbiter_sva.sv"


def diagnostics(rtl):
    compilation = ast.Compilation()
    compilation.addSyntaxTree(syntax.SyntaxTree.fromText(rtl + "\n" + SVA.read_text(encoding="utf8")))
    return compilation.getAllDiagnostics()


@unittest.skipIf(pyslang is None, "pyslang is required for semantic elaboration")
class AxiWriteArbiterSvaSemanticsTest(unittest.TestCase):
    def test_bound_assertions_elaborate(self):
        errors = [str(d.code) for d in diagnostics(RTL.read_text(encoding="utf8")) if d.isError()]
        self.assertEqual(errors, [])

    def test_missing_strobe_port_is_rejected(self):
        rtl = RTL.read_text(encoding="utf8")
        self.assertIn("m_wstrb", rtl)
        errors = [str(d.code) for d in diagnostics(rtl.replace("m_wstrb", "m_strb_fault")) if d.isError()]
        self.assertTrue(errors, "wildcard bind must reject a missing asserted signal")


if __name__ == "__main__":
    unittest.main()
