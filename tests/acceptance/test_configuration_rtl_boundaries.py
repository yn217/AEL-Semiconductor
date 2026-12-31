"""#339: compare the checked-in FIFO RTL elaboration with an independent width oracle.

The 1..16 legal domain is the acceptance fixture's declared domain. It is not
inferred from RTL. No simulation or product verification pass is implied.
"""
from pathlib import Path
import unittest

from sael.analysis.elaboration import compile_profile
from sael.core.configuration_contract import resolve


RTL = Path(__file__).resolve().parents[2] / "examples/sync_fifo/rtl/sync_fifo.sv"


def pointer_width(depth):
    bits = 0
    while 1 << bits < depth:
        bits += 1
    return max(1, bits)


def elaborate(text, depth):
    return compile_profile(dict(sources=[dict(id="RTL", path="sync_fifo.sv", text=text)], includes=[],
                                tops=["sync_fifo"], defines={}, parameters={"DEPTH": depth}, includeDirs=[]))


class ConfigurationRtlBoundaryTest(unittest.TestCase):
    def test_declared_boundaries_and_rtl_width(self):
        text = RTL.read_text(encoding="utf-8")
        specs = {"DEPTH": dict(type="UInt", minimum=1, maximum=16, default=8),
                 "PTR_W": dict(type="UInt", derivedExpr="max(1, clog2(DEPTH))")}
        for depth in (1, 3, 5, 16):
            with self.subTest(depth=depth):
                result = elaborate(text, depth)
                self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
                item = next(i for i in result["items"] if i["path"] == "sync_fifo")
                self.assertEqual(int(item["parameters"]["PTR_W"]), pointer_width(depth))
                self.assertEqual(resolve(specs, {"DEPTH": depth})["parameters"]["PTR_W"]["value"], pointer_width(depth))
        for depth in (0, 17):
            self.assertEqual(resolve(specs, {"DEPTH": depth})["parameters"]["DEPTH"]["legalStatus"], "illegal")

    def test_injected_rtl_width_fault_is_detectable(self):
        text = RTL.read_text(encoding="utf-8")
        faulty = text.replace("$clog2(DEPTH) : 1", "$clog2(DEPTH) - 1 : 1", 1)
        self.assertNotEqual(faulty, text)
        result = elaborate(faulty, 3)
        self.assertEqual(result["status"], "elaborated", result.get("diagnostics"))
        self.assertNotEqual(int(result["items"][0]["parameters"]["PTR_W"]), pointer_width(3))
