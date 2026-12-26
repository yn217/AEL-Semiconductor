import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from api_read import View
from hwfw_consistency import compare_registers, w1c_rmw_hazards
from hwfw_view import analyze_model, fixture_view


class HwFwViewTests(unittest.TestCase):
    def test_fixture_and_unknown(self):
        rows = {s["id"]: s["findings"] for s in fixture_view()["scenarios"]}
        self.assertEqual({f["status"] for f in rows["matching"]}, {"match_scoped"})
        self.assertEqual({f["kind"] for f in rows["mismatch"] if f["status"] == "diff_candidate"},
                         {"address", "access", "reset"})
        self.assertIn("unknown", {f["status"] for f in rows["unknown"]})
        self.assertEqual([f["ref"] for f in rows["rmw"]], ["B"])

    def test_duplicate_names_and_large_bit_range(self):
        with self.assertRaises(ValueError):
            compare_registers([{"name": "A"}] * 2, [])
        fields = [dict(name="A", lsb=0, msb=10**9, access="W1C")]
        self.assertEqual(len(w1c_rmw_hazards(fields, 1, 1, set())), 1)
        with self.assertRaises(ValueError):
            analyze_model(dict(hw=[], fw=[], rmw=dict(fields=[], intended=[], old=-1, data=0)))

    def test_explicit_source_references_are_preserved_per_side(self):
        hw = [dict(name="R", address=1, sourceRefs=["HW-REG"],
                   fields=[dict(name="F", access="W1C", sourceRefs=["HW-FIELD"])])]
        fw = [dict(name="R", address=1, sourceRefs=["FW-REG"],
                   fields=[dict(name="F", access="RW", sourceRefs=["FW-FIELD"])])]
        findings = compare_registers(hw, fw)
        self.assertEqual((findings[0]["hwRefs"], findings[0]["fwRefs"]), (["HW-REG"], ["FW-REG"]))
        access = next(f for f in findings if f["kind"] == "access")
        self.assertEqual((access["hwRefs"], access["fwRefs"]), (["HW-FIELD"], ["FW-FIELD"]))

    def test_registered_route_and_permissions(self):
        model = dict(hw=[dict(name="A", address=0, fields=[])],
                     fw=[dict(name="A", address=1, fields=[])])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            path.write_text(json.dumps(model), encoding="utf8")
            source = SimpleNamespace(path=path, stamp=(0, 0, path.stat().st_size), hash="abc",
                                     check=lambda stream: None)
            view = View.__new__(View)
            view.model = SimpleNamespace(profile="P", diagnostics=[], sources={"ART": source})
            view.snapshot, view.key = "S", b"test-key"
            view.records, view.denied = {"ART": {"kind": "Artifact"}}, set()
            query = dict(snapshot="S", profile="P", artifact="ART")
            code, body = view.get("/api/v1/hwfw-consistency", query)
            self.assertEqual(code, 200)
            self.assertEqual(body["data"]["scenarios"][0]["findings"][0]["status"], "diff_candidate")
            self.assertEqual(view.get("/api/v1/hwfw-consistency", dict(query, targetProfile="other"))[0], 409)
            view.denied.add("ART")
            self.assertEqual(view.get("/api/v1/hwfw-consistency", query)[0], 403)


if __name__ == "__main__":
    unittest.main()
