"""REM-019: a listed decision case stays addressable without enumerating the full product."""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import combination_read_api as api

ROOT = Path(__file__).resolve().parents[2]


class ListedCaseDetailTest(unittest.TestCase):
    def test_list_then_detail_beyond_full_index_limit(self):
        cases = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))["cases"]
        table = next(c["record"] for c in cases if c["valid"] and c["record"]["kind"] == "DecisionTable")
        model = SimpleNamespace(by_kind={"DecisionTable": [table]}, profile=table["profileId"],
                                snapshot_id="S", reviews={}, resolved=set(), records={}, anchor_spans={})
        view = SimpleNamespace(model=model, snapshot="S", key=b"test")
        params = dict(snapshot="S", profile=model.profile, limit="1")
        with patch.object(api, "CASE_INDEX_MAX", 1):
            status, page = api.get(view, "/api/v1/decision-tables/" + table["id"] + "/cases", params)
            self.assertEqual(status, 200, page)
            self.assertGreater(int(page["data"]["total"]), 1)
            case = page["data"]["items"][0]
            path = "/api/v1/decision-tables/" + table["id"] + "/cases/" + case["id"]
            status, detail = api.get(view, path, dict(snapshot="S", profile=model.profile))
            self.assertEqual(status, 200, detail)
            self.assertEqual(detail["data"]["case"]["id"], case["id"])
            self.assertEqual(detail["data"]["ordinal"], case["ordinal"])
            status, _ = api.get(view, path, dict(snapshot="old", profile=model.profile))
            self.assertEqual(status, 409)
            unknown = path.rsplit("/", 1)[0] + "/DC-" + "0" * 64
            status, _ = api.get(view, unknown, dict(snapshot="S", profile=model.profile))
            self.assertEqual(status, 503)


if __name__ == "__main__":
    unittest.main()
