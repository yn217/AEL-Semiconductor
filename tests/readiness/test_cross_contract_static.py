"""Fault controls for the cross-contract static auditor."""
import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[2] / "tools" / "validate_cross_contract_static.py"
spec = importlib.util.spec_from_file_location("cross_contract", MODULE)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class StaticAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.inventory = {"baseline": "synthetic", "paths": ["docs", "api", "schemas"],
                          "sourceBlobs": {}}
        self.old = {"paths": {"/old": {"get": {}}}, "components": {"schemas": {"Old": {"type": "string"}}}}
        self.new = copy.deepcopy(self.old)
        self.new["paths"]["/new"] = {"get": {}}
        self.record = {"oneOf": [{"$ref": "#/$defs/old"}],
                       "$defs": {"old": {"properties": {"kind": {"const": "Old"}}}}}
        self.comb = {"oneOf": [{"$ref": "#/$defs/new"}],
                     "$defs": {"new": {"properties": {"kind": {"const": "New"}}}}}
        self.new["components"]["schemas"]["Comb_new"] = copy.deepcopy(self.comb["$defs"]["new"])
        self.put("README.md", "[doc](docs/a.md)\n")
        self.put("docs/a.md", "[root](../README.md#heading)\n")
        self.put("api/openapi.json", self.old)
        self.put("api/combination-openapi-candidate.json", self.new)
        self.put("schemas/record.schema.json", self.record)
        self.put("schemas/combination-record-candidate.schema.json", self.comb)

    def tearDown(self):
        self.temp.cleanup()

    def put(self, p, value):
        data = (value if isinstance(value, str) else json.dumps(value)).encode()
        path = self.root / p
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        if p not in self.inventory["paths"]:
            self.inventory["paths"].append(p)
        self.inventory["sourceBlobs"][p] = audit.git_blob(data)

    def check(self):
        return audit.audit(self.root, self.inventory)

    def test_normal(self):
        result = self.check()
        self.assertFalse(audit.has_errors(result))
        self.assertEqual(result["local"], 2)
        self.assertEqual(result["mirroredDefinitions"], 1)

    def test_broken_path(self):
        self.put("README.md", "[bad](docs/missing.md)")
        self.assertEqual(len(self.check()["broken"]), 1)

    def test_unresolved_ref(self):
        self.new["components"]["schemas"]["Bad"] = {"$ref": "#/components/schemas/Missing"}
        self.put("api/combination-openapi-candidate.json", self.new)
        self.assertEqual(len(self.check()["unresolved"]), 1)

    def test_legacy_path_drift(self):
        self.new["paths"]["/old"] = {"post": {}}
        self.put("api/combination-openapi-candidate.json", self.new)
        self.assertEqual(self.check()["changedLegacyPaths"], ["/old"])

    def test_legacy_component_drift(self):
        self.new["components"]["schemas"]["Old"] = {"type": "number"}
        self.put("api/combination-openapi-candidate.json", self.new)
        self.assertEqual(self.check()["changedLegacyComponents"], ["schemas/Old"])

    def test_mirror_drift(self):
        self.new["components"]["schemas"]["Comb_new"] = {"type": "null"}
        self.put("api/combination-openapi-candidate.json", self.new)
        self.assertEqual(self.check()["changedMirroredDefinitions"], ["new"])

    def test_kind_overlap(self):
        self.comb["$defs"]["new"]["properties"]["kind"]["const"] = "Old"
        self.put("schemas/combination-record-candidate.schema.json", self.comb)
        self.assertEqual(self.check()["kindOverlap"], ["Old"])

    def test_source_hash_mismatch(self):
        (self.root / "README.md").write_text("changed", encoding="utf-8")
        self.assertTrue(self.check()["sourceErrors"])

    def test_pointer_escape(self):
        self.assertEqual(audit.pointer({"a/b~": [42]}, "#/a~1b~0/0"), 42)
        with self.assertRaises(KeyError):
            audit.pointer({"a": [42]}, "#/a/-1")


if __name__ == "__main__":
    unittest.main()
