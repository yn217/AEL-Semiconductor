"""Check comparison scenario identifiers against the registered FIFO snapshot."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import model_loader


class WorkbenchContractReferences(unittest.TestCase):
    def test_post_allowlist_requires_documented_operations(self):
        from check_mvp_contracts import validate_post_allowlist
        source = 'class Handler:\n def handle_post(self):\n  if self.path not in ("/api/v1/example",): pass\n'
        validate_post_allowlist(source, {"paths": {"/api/v1/example": {"post": {}}}})
        with self.assertRaises(ValueError):
            validate_post_allowlist(source, {"paths": {}})

    def test_get_routes_require_documented_operations(self):
        from check_mvp_contracts import validate_get_routes
        source = 'class Handler:\n def respond(self):\n  if url.path == "/api/v1/example": pass\n'
        validate_get_routes(source, {"paths": {"/api/v1/example": {"get": {}}}})
        with self.assertRaises(ValueError):
            validate_get_routes(source, {"paths": {}})

    def test_openapi_local_references_and_source_pin_contract(self):
        from check_mvp_contracts import validate_local_refs
        from jsonschema import Draft202012Validator
        api = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf8"))
        validate_local_refs(api)
        validate_local_refs({"a/b": [1], "ref": {"$ref": "#/a~1b/0"}})
        for ref in ("#/missing", "#/a~2b", "#/a/-1", "https://example.com/schema"):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                validate_local_refs({"a": [1], "ref": {"$ref": ref}})
        schema = api["paths"]["/api/v1/source-pin"]["post"]["requestBody"]["content"]["application/json"]["schema"]
        validator = Draft202012Validator(schema)
        self.assertTrue(validator.is_valid({"snapshotId": "a" * 64, "artifactId": "ART-RTL", "hash": "b" * 64}))
        self.assertFalse(validator.is_valid({"snapshotId": "a" * 64, "artifactId": "ART-RTL"}))

    def test_composite_link_counts_match_comparison_contract(self):
        from browse import BrowseIndex
        from serve import display_records
        contract = json.loads((ROOT / "tests/contracts/workbench-scenarios.json").read_text(encoding="utf8"))
        scenario = next(s for s in contract["scenarios"] if s["id"] == "E2E-CMP-02")
        expected = {s["assert"]: s["value"] for s in scenario["steps"] if "assert" in s}
        model = model_loader.load(ROOT / "examples/sync_fifo")
        result = BrowseIndex(display_records(model)).impact_page("REQ-FIFO-003")
        self.assertEqual(result["direct"], expected["directImplementationCount"])
        self.assertEqual(result["indirect"], expected["indirectImplementationCount"])
        self.assertEqual(result["activeCount"], expected["uniqueIndirectRtlAnchorCount"])

    def test_scenario_references(self):
        contract = json.loads((ROOT / "tests/contracts/workbench-scenarios.json").read_text(encoding="utf8"))
        model = model_loader.load(ROOT / "examples/sync_fifo")
        self.assertFalse(model.fatal, model.diagnostics)
        ids = set(model.records)
        scenarios = contract["scenarios"]
        self.assertEqual(len({s["id"] for s in scenarios}), len(scenarios))
        for scenario in scenarios:
            for step in scenario["steps"]:
                ref = step.get("id")
                if ref and ref.startswith(("REQ-", "TR-", "ANC-", "VP-", "ART-", "SVA-")):
                    with self.subTest(scenario=scenario["id"], ref=ref):
                        self.assertIn(ref, ids)


if __name__ == "__main__":
    unittest.main()
