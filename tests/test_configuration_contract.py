from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import configuration_contract as cc

PARAMS = {
    "DEPTH": {"type": "UInt", "minimum": 1, "default": 8},
    "PTR_W": {"type": "UInt", "derivedExpr": "clog2(DEPTH)"},
}


class ConfigurationContractTests(unittest.TestCase):
    def test_topological_order_and_cycle(self):
        self.assertEqual(cc.dependency_order(PARAMS)["order"], ["DEPTH", "PTR_W"])
        cyc = {"A": {"type": "UInt", "derivedExpr": "B+1"}, "B": {"type": "UInt", "derivedExpr": "A+1"}}
        r = cc.dependency_order(cyc)
        self.assertEqual(r["status"], "cycle")
        self.assertEqual(r["cycle"][0], r["cycle"][-1])
        self.assertEqual(cc.resolve(cyc)["status"], "unknown")  # CFG-D05

    def test_provenance(self):
        r = cc.resolve(PARAMS)
        self.assertEqual(r["parameters"]["DEPTH"]["source"], "default")
        self.assertEqual(r["parameters"]["PTR_W"]["source"], "derived")
        r = cc.resolve(PARAMS, {"DEPTH": 3})
        self.assertEqual(r["parameters"]["DEPTH"]["source"], "profile_override")

    def test_pointer_width(self):
        # CFG-D01 / D02 (width via clog2 of 12/90; DEPTH=1 gives 0, which is not a legal width)
        r = cc.resolve(PARAMS, {"DEPTH": 3})
        self.assertEqual(r["parameters"]["PTR_W"]["value"], 2)
        self.assertEqual(cc.width("clog2(DEPTH)", r)["value"], 2)
        r1 = cc.resolve(PARAMS, {"DEPTH": 1})
        self.assertEqual(r1["parameters"]["PTR_W"]["legalStatus"], "unknown")
        self.assertEqual(cc.width("max(1, clog2(DEPTH))", r1)["value"], 1)
        self.assertEqual(cc.width("clog2(DEPTH)", r1)["status"], "error")

    def test_legal_domain_and_unknown(self):
        # CFG-D03
        self.assertEqual(cc.resolve(PARAMS, {"DEPTH": 0})["parameters"]["DEPTH"]["legalStatus"], "illegal")
        self.assertEqual(cc.resolve(PARAMS, {"DEPTH": 0})["status"], "illegal")
        self.assertEqual(cc.resolve(PARAMS, {"NOPE": 1})["status"], "illegal")
        nodefault = {"N": {"type": "UInt"}}
        r = cc.resolve(nodefault)
        self.assertEqual(r["parameters"]["N"]["legalStatus"], "unknown")
        self.assertNotIn("value", r["parameters"]["N"])
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(cc.width("N", r)["status"], "unknown")

    def test_constraints(self):
        c = [{"predicateText": "DEPTH <= 16", "reason": "max"}]
        self.assertEqual(cc.resolve(PARAMS, {"DEPTH": 4}, c)["status"], "legal")
        self.assertEqual(cc.resolve(PARAMS, {"DEPTH": 32}, c)["status"], "illegal")
        u = cc.resolve(PARAMS, {"DEPTH": 4}, [{"predicateText": "OTHER > 1"}, {}])
        self.assertEqual([x["legalStatus"] for x in u["constraints"]], ["unknown", "unknown"])
        self.assertEqual(u["status"], "unknown")

    def test_coverage(self):
        self.assertEqual(cc.coverage(4, ["a", "b"])["rate"], 0.5)
        for size in (None, "unknown", 0, float("inf")):
            self.assertIsNone(cc.coverage(size, ["a"])["rate"])
        self.assertEqual(cc.coverage(1, ["a", "b"])["rateStatus"], "inconsistent")

    def test_active_instance_diff(self):
        def inst(i, active, w=8):
            return {"pathSegments": [{"kind": "instance", "name": "top"},
                                     {"kind": "array_index", "name": "g", "index": i}],
                    "active": active, "definition": "m", "parameters": {"W": w}}
        left = [inst(0, True), inst(1, True), inst(2, False)]
        right = [inst(0, True, 16), inst(2, True), inst(3, False)]
        d = cc.active_instance_diff(left, right)
        self.assertEqual(len(d["added"]), 1)
        self.assertEqual(len(d["removed"]), 1)
        self.assertEqual(len(d["changed"]), 1)
        self.assertEqual(cc.active_instance_diff(left, left), {"added": [], "removed": [], "changed": []})


if __name__ == "__main__":
    unittest.main()
