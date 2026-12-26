import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from jsonschema import Draft202012Validator
import combination_read_api as api

ROOT = Path(__file__).resolve().parents[1]


class CanonicalCombinationReadTest(unittest.TestCase):
    def test_canonical_records_and_openapi_responses(self):
        cases = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))["cases"]
        kinds = ("DecisionTable", "OperationDefinition", "InteractionCase")
        groups = {kind: [c["record"] for c in cases if c["valid"] and c["record"]["kind"] == kind]
                  for kind in kinds}
        model = SimpleNamespace(by_kind=groups, profile="default", snapshot_id="S", reviews={},
                                resolved=set(), records={}, anchor_spans={})
        view = SimpleNamespace(model=model, snapshot="S", key=b"test")
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text("utf8"))
        paths = [
            ("/api/v1/decision-tables", "/api/v1/decision-tables", {}),
            ("/api/v1/decision-tables/DT-FIFO/cases", "/api/v1/decision-tables/{id}/cases", {}),
            ("/api/v1/operations", "/api/v1/operations", {}),
            ("/api/v1/interaction-cases", "/api/v1/interaction-cases", {}),
            ("/api/v1/interaction-matrix", "/api/v1/interaction-matrix", {"relationKind": "same_edge"}),
        ]
        _, page = api.get(view, paths[1][0], dict(snapshot="S", profile="default", limit="1"))
        case_id = page["data"]["items"][0]["id"]
        paths += [(f"/api/v1/decision-tables/DT-FIFO/cases/{case_id}",
                   "/api/v1/decision-tables/{id}/cases/{caseId}", {}),
                  ("/api/v1/interaction-cases/IC-FIFO-FULL", "/api/v1/interaction-cases/{id}", {})]
        for url, path, params in paths:
            with self.subTest(path=path):
                status, body = api.get(view, url, dict(snapshot="S", profile="default", **params))
                self.assertEqual(status, 200, body)
                schema = spec["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
                Draft202012Validator(dict(schema, components=spec["components"])).validate(body)
        status, _ = api.get(view, paths[0][0], dict(snapshot="old", profile="default"))
        self.assertEqual(status, 409)
