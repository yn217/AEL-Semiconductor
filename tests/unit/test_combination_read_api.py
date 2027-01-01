"""REM-019: combination list/detail/aggregate read routes."""
import shutil
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import combination_read_api as api
import interaction_preview as ip
from api_read import View
from model_loader import load


class CombinationSortedKeysTest(unittest.TestCase):
    def test_sorted_keys_are_reused_only_for_the_same_snapshot_generation(self):
        view = SimpleNamespace(model=object())
        calls = []
        def build():
            calls.append(1)
            return ["A", "B"]
        first = api._sorted_keys(view, "operations", "g1", build)
        self.assertIs(api._sorted_keys(view, "operations", "g1", build), first)
        api._sorted_keys(view, "operations", "g2", build)
        view.model = object()
        api._sorted_keys(view, "operations", "g1", build)
        self.assertEqual(len(calls), 3)


class CombinationReadApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        model = load(ROOT / "examples/sync_fifo")
        model.preview_link_lock = threading.Lock()
        model.preview_link_index = None
        cls.view = View(model)

    def get(self, path, status=200, **params):
        params.setdefault("snapshot", self.view.snapshot)
        params.setdefault("profile", self.view.model.profile)
        code, body = api.get(self.view, "/api/v1/" + path, params)
        self.assertEqual(code, status, body)
        if status == 200:
            self.assertEqual(set(body), {"snapshotId", "profileId", "data", "diagnostics", "nextCursor"})
        else:
            self.assertEqual(set(body), {"code", "message", "diagnosticId", "retryable", "details"})
        return body

    def test_indexed_empty_list_is_success_not_unavailable(self):
        empty = ({"operations": {}}, {}, {}, "empty", SimpleNamespace(case_ids=[], operations=[]))
        with patch.object(api, "_interaction", return_value=empty):
            body = self.get("operations")
        self.assertEqual(body["data"], [])
        self.assertIsNone(body["nextCursor"])

    def test_invalid_preview_content_is_422(self):
        with patch.object(api, "_operations", side_effect=ValueError("bad")):
            body = self.get("operations", status=422)
        self.assertEqual(body["code"], "HTTP_422")

    def pages(self, path, items, **params):
        seen, cursor = [], None
        while True:
            extra = dict(params, limit="1", **({"cursor": cursor} if cursor else {}))
            body = self.get(path, **extra)
            seen += items(body["data"])
            cursor = body["nextCursor"]
            if not cursor:
                return seen

    def test_case_list_skips_evidence_expansion_but_detail_keeps_it(self):
        import combination_preview
        path = 'decision-tables/DT-FIFO-PREVIEW/cases'
        with patch.object(combination_preview, 'related_links', wraps=combination_preview.related_links) as expand:
            row = self.get(path, limit='1')['data']['items'][0]
            expand.assert_not_called()
            detail = self.get(path + '/' + row['id'])['data']
            expand.assert_called_once()
        self.assertEqual(detail['case']['id'], row['id'])
        self.assertEqual(detail['case']['cells'], row['cells'])
        self.assertIn('anchors', detail)

    def test_lists_page_without_duplicates_and_match_unpaged(self):
        whole = self.get("operations")["data"]
        self.assertEqual([x["id"] for x in whole], sorted(x["id"] for x in whole))
        self.assertEqual(self.pages("operations", lambda d: [x["id"] for x in d]), [x["id"] for x in whole])
        everything = self.get("interaction-cases")["data"]
        ids = [c["id"] for c in everything]
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(self.pages("interaction-cases", lambda d: [x["id"] for x in d]), ids)
        self.assertEqual(self.get("decision-tables")["data"][0]["id"], "DT-FIFO-PREVIEW")

    def test_public_case_projection_has_context_and_only_contract_cell_fields(self):
        row = self.get("decision-tables/DT-FIFO-PREVIEW/cases", limit="1")["data"]["items"][0]
        self.assertEqual((row["tableRef"], row["snapshotId"], row["profileId"]),
                         ("DT-FIFO-PREVIEW", self.view.snapshot, self.view.model.profile))
        self.assertNotIn("classificationReview", row)
        for cell in row["cells"]:
            self.assertNotIn("candidateBasis", cell)
            self.assertNotIn("verificationState", cell)

    def test_case_cursor_rejects_changed_review_generation(self):
        path = "decision-tables/DT-FIFO-PREVIEW/cases"
        cursor = self.get(path, limit="1")["nextCursor"]
        with patch.object(api, "_case_generation", return_value="changed-review"):
            self.assertEqual(self.get(path, status=409, cursor=cursor)["code"], "HTTP_409")

    def test_case_scan_rejects_mixed_review_pages_in_both_sorts(self):
        path = "decision-tables/DT-FIFO-PREVIEW/cases"
        original = api._decision_page
        def changed(*args, **kwargs):
            page = original(*args, **kwargs)
            page["reviewDigest"] = "changed-during-scan"
            return page
        with patch.object(api, "_decision_page", side_effect=changed):
            for sort in ("ordinal", "id"):
                self.assertEqual(self.get(path, status=409, sort=sort, limit="1")["code"], "HTTP_409")

    def test_case_detail_rejects_changed_review_generation(self):
        path = "decision-tables/DT-FIFO-PREVIEW/cases"
        row = self.get(path, limit="1")["data"]["items"][0]
        original = api._decision_page
        def changed(*args, **kwargs):
            page = original(*args, **kwargs)
            page["reviewDigest"] = "changed-during-detail"
            return page
        with patch.object(api, "_decision_page", side_effect=changed):
            self.assertEqual(self.get(path + "/" + row["id"], status=409)["code"], "HTTP_409")

    def test_cases_page_by_ordinal_and_state_filter(self):
        path = "decision-tables/DT-FIFO-PREVIEW/cases"
        whole = self.get(path, limit="200")["data"]
        total = int(whole["total"])
        if total <= 200:
            self.assertTrue(whole["complete"])
            self.assertEqual(len(whole["items"]), total)
        paged = self.pages(path, lambda d: [x["id"] for x in d["items"]])
        self.assertEqual(paged, [x["id"] for x in whole["items"]] if whole["complete"] else paged)
        self.assertEqual(len(paged), len(set(paged)))
        first = self.get(path, limit="1")["data"]["items"][0]
        self.assertEqual(first["ordinal"], "0")
        state = first["cells"][0]["specificationState"]
        filtered = self.get(path, state=state, limit="200")
        self.assertIsNone(filtered["data"]["total"])
        for item in filtered["data"]["items"]:
            self.assertIn(state, [c["specificationState"] for c in item["cells"]])
        self.assertIn(first["id"], [x["id"] for x in filtered["data"]["items"]])

    def test_cases_sorted_by_id_pages_match_unpaged(self):
        path = "decision-tables/DT-FIFO-PREVIEW/cases"
        whole = self.get(path, sort="id", limit="200")["data"]
        ids = [x["id"] for x in whole["items"]]
        self.assertEqual(ids, sorted(ids))
        if whole["complete"]:
            self.assertEqual(self.pages(path, lambda d: [x["id"] for x in d["items"]], sort="id"), ids)
        ordinal_cursor = self.get(path, limit="1")["nextCursor"]
        self.get(path, 400, sort="id", cursor=ordinal_cursor)

    def test_case_detail(self):
        item = self.get("decision-tables/DT-FIFO-PREVIEW/cases", limit="3")["data"]["items"][-1]
        detail = self.get(f"decision-tables/DT-FIFO-PREVIEW/cases/{item['id']}")["data"]
        self.assertEqual(detail["case"]["id"], item["id"])
        self.assertEqual(detail["ordinal"], item["ordinal"])
        self.get("decision-tables/DT-FIFO-PREVIEW/cases/NOPE", 404)
        self.get("decision-tables/OTHER/cases", 404)
        self.get("decision-tables/OTHER/cases/X", 404)

    def test_interaction_filters_and_detail(self):
        for kind in api.RELATIONS:
            for case in self.get("interaction-cases", relationKind=kind)["data"]:
                self.assertIn(kind, [r["kind"] for r in case["relations"]])
        first = self.get("interaction-cases", limit="1")["data"][0]
        self.assertEqual(self.get(f"interaction-cases/{first['id']}")["data"], first)
        self.get("interaction-cases/NOPE", 404)
        self.get("interaction-cases", 400, operationA="READ")
        self.get("interaction-cases", 400, operationA="READ", operationB="WRITE")
        a = self.get("interaction-cases", operationA="READ", operationB="WRITE", relationKind="same_edge")
        b = self.get("interaction-cases", operationA="WRITE", operationB="READ", relationKind="same_edge")
        self.assertEqual(a["data"], b["data"])

    def test_matrix_counts_unique_cases_without_double_counting(self):
        for kind in api.RELATIONS:
            full = self.get("interaction-matrix", relationKind=kind)
            data = full["data"]
            self.assertTrue(data["complete"])
            self.assertEqual(data["totalCells"], str(len(data["cells"])))
            by_kind = {c["id"] for c in self.get("interaction-cases", relationKind=kind)["data"]}
            self.assertEqual(data["uniqueCaseCount"], str(len(by_kind)))
            pairs = [(c["operationA"], c["operationB"]) for c in data["cells"]]
            self.assertEqual(len(pairs), len(set(pairs)))
            if kind == "same_edge":
                self.assertTrue(all(a <= b for a, b in pairs))
            paged = self.pages("interaction-matrix", lambda d: [(c["operationA"], c["operationB"]) for c in d["cells"]],
                               relationKind=kind)
            self.assertEqual(paged, pairs)
        self.get("interaction-matrix", 400)
        self.get("interaction-matrix", 400, relationKind="bogus")

    def test_cursor_binding_and_generation(self):
        cursor = self.get("operations", limit="1")["nextCursor"]
        self.assertTrue(cursor)
        self.get("operations", 400, cursor=cursor + "x")
        self.get("operations", 400, cursor="garbage")
        self.get("interaction-cases", 400, cursor=cursor)
        cases = self.get("interaction-cases", limit="1")["nextCursor"]
        self.get("interaction-cases", 400, cursor=cases, relationKind="before")
        stale = api._encode_cursor(self.view, dict(e="operations", s=self.view.snapshot,
                                                    p=self.view.model.profile, f={}, g="old", k="A"))
        error = self.get("operations", 409, cursor=stale)
        self.assertTrue(error["retryable"])
        self.get("operations", 409, cursor=cursor, snapshot="old")

    def test_argument_errors_and_conflicts(self):
        self.get("operations", 409, profile="other")
        self.get("operations", 409, snapshot="old")
        code, _ = api.get(self.view, "/api/v1/operations", {"profile": "default"})
        self.assertEqual(code, 400)
        self.get("operations", 400, limit="201")
        self.get("operations", 400, limit="0")
        self.get("operations", 400, extra="1")
        self.get("decision-tables/DT-FIFO-PREVIEW/cases", 400, sort="bogus")
        self.get("decision-tables/DT-FIFO-PREVIEW/cases", 400, state="bogus")

    def test_unindexed_is_503_not_empty(self):
        with tempfile.TemporaryDirectory() as root:
            view = SimpleNamespace(model=SimpleNamespace(root=Path(root), profile="default", snapshot_id="S"),
                                   snapshot="S", key=b"k" * 32)
            for path in ("operations", "decision-tables", "interaction-cases", "interaction-matrix"):
                params = dict(snapshot="S", profile="default")
                if path == "interaction-matrix":
                    params["relationKind"] = "before"
                code, body = api.get(view, "/api/v1/" + path, params)
                self.assertEqual((code, body["code"]), (503, "HTTP_503"), path)

    @contextmanager
    def fixture_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "sync_fifo"
            shutil.copytree(ROOT / "examples/sync_fifo", root)
            model = load(root)
            model.preview_link_lock = threading.Lock()
            model.preview_link_index = None
            yield View(model), root / "analysis/decision-table-preview.json"

    def test_matrix_unplanned_count_matches_case_status(self):
        _, cases, pairs, _, _ = ip.load_interaction(self.view.model, indexed=True)
        for kind in api.RELATIONS:
            for cell in self.get("interaction-matrix", relationKind=kind)["data"]["cells"]:
                ids = pairs[(kind, cell["operationA"], cell["operationB"])]
                expected = sum(ip.case_status(self.view.model, cases[c])["plan"]["state"] != "planned" for c in ids)
                self.assertEqual(cell["unplannedCount"], str(expected))

    def test_indexed_empty_result_is_200_not_503(self):
        body = self.get("interaction-cases", operationA="READ", operationB="READ", relationKind="before")
        self.assertEqual((body["data"], body["nextCursor"]), ([], None))

    def test_pair_filter_distinguishes_unknown_and_non_operation_ids(self):
        _, _, _, _, _ = api._interaction(self.view)
        non_operation = next(key for key, record in self.view.model.records.items()
                             if record.get('kind') == 'Artifact')
        self.get('interaction-cases', 422, operationA=non_operation, operationB='READ', relationKind='before')
        self.get('interaction-cases', 404, operationA='NO-SUCH-OP', operationB='READ', relationKind='before')

    def test_scan_budget_returns_partial_page_with_resumable_cursor(self):
        path = "decision-tables/DT-FIFO-PREVIEW/cases"
        head = self.get(path, limit="2")["data"]["items"]
        seen = {cell["specificationState"] for row in head for cell in row["cells"]}
        absent = [s for s in ("defined", "undefined", "unknown", "conflict", "needs_review") if s not in seen]
        self.assertTrue(absent)
        with patch.object(api, "SCAN_BUDGET", 2):
            body = self.get(path, state=absent[0], limit="1")
            self.assertEqual(body["data"]["items"], [])
            self.assertIn("COMB-SCAN-BUDGET", [d["ruleId"] for d in body["diagnostics"]])
            self.assertTrue(body["nextCursor"])
            resumed = self.get(path, state=absent[0], limit="1", cursor=body["nextCursor"])
            self.assertEqual(resumed["data"]["items"], [])

    def test_unlisted_case_detail_is_503_when_case_index_exceeds_limit(self):
        case_id = self.get("decision-tables/DT-FIFO-PREVIEW/cases", limit="1")["data"]["items"][0]["id"]
        path = f"/api/v1/decision-tables/DT-FIFO-PREVIEW/cases/{case_id}"
        with self.fixture_copy() as (view, _):
            params = dict(snapshot=view.snapshot, profile=view.model.profile)
            with patch.object(api, "CASE_INDEX_MAX", 1):
                code, body = api.get(view, path, params)
            self.assertEqual((code, body["code"]), (503, "HTTP_503"))
            code, _ = api.get(view, path, params)
            self.assertEqual(code, 200)

    def test_unreadable_preview_is_422(self):
        with self.fixture_copy() as (view, preview):
            preview.write_text("{not json", encoding="utf-8")
            code, body = api.get(view, "/api/v1/decision-tables/DT-FIFO-PREVIEW/cases",
                                 dict(snapshot=view.snapshot, profile=view.model.profile))
            self.assertEqual((code, body["code"]), (422, "HTTP_422"))

    def test_replaced_preview_on_same_snapshot_rejects_old_cursor(self):
        path = "/api/v1/decision-tables/DT-FIFO-PREVIEW/cases"
        with self.fixture_copy() as (view, preview):
            params = dict(snapshot=view.snapshot, profile=view.model.profile, limit="1")
            code, first = api.get(view, path, params)
            self.assertEqual(code, 200)
            preview.write_text(preview.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            code, body = api.get(view, path, dict(params, cursor=first["nextCursor"]))
            self.assertEqual((code, body["code"]), (409, "HTTP_409"))
            code, body = api.get(view, path, params)
            self.assertEqual((code, body["data"]["items"][0]["ordinal"]), (200, "0"))


class LegacyCoexistenceTest(unittest.TestCase):
    """Existing read routes must be unaffected by the candidate routes (OpenAPI not yet adopted)."""
    LEGACY = ("snapshots/current", "diagnostics", "matrix", "patterns")

    @classmethod
    def setUpClass(cls):
        model = load(ROOT / "examples/sync_fifo")
        model.preview_link_lock = threading.Lock()
        model.preview_link_index = None
        cls.view = View(model)

    def params(self, route):
        return {"profile": self.view.model.profile, "snapshot": self.view.snapshot}

    def test_legacy_routes_are_not_claimed_by_combination_api(self):
        for route in self.LEGACY + ("interaction-preview", "decision-preview", "gap-drafts", "entities/X"):
            self.assertFalse(api.matches("/api/v1/" + route), route)
        for route in ("operations", "interaction-cases", "interaction-matrix", "decision-tables"):
            self.assertTrue(api.matches("/api/v1/" + route), route)

    def test_legacy_current_snapshot_and_error_envelope_unchanged(self):
        code, body = self.view.get("/api/v1/snapshots/current", self.params("snapshots/current"))
        self.assertEqual(code, 200)
        self.assertEqual(body["data"]["snapshotId"], self.view.snapshot)
        self.assertEqual(set(body["data"]), {"snapshotId", "profileId", "revision", "dirty", "createdAt", "indexState"})
        code, body = self.view.get("/api/v1/entities/NOPE", self.params("entities"))
        self.assertEqual(set(body), {"code", "message", "diagnosticId", "retryable", "details"})

    def test_legacy_responses_identical_before_and_after_combination_reads(self):
        before = {r: self.view.get("/api/v1/" + r, self.params(r)) for r in self.LEGACY}
        for r in ("operations", "interaction-cases", "decision-tables"):
            code, _ = api.get(self.view, "/api/v1/" + r, self.params(r))
            self.assertEqual(code, 200)
        after = {r: self.view.get("/api/v1/" + r, self.params(r)) for r in self.LEGACY}
        self.assertEqual(before, after)

    def test_legacy_stale_snapshot_still_409_with_same_shape(self):
        legacy = self.view.get("/api/v1/snapshots/current", dict(profile="default"))
        self.assertEqual(legacy[0], 200)
        old = self.view.get("/api/v1/diagnostics", dict(profile=self.view.model.profile, snapshot="old"))
        new = api.get(self.view, "/api/v1/operations", dict(profile=self.view.model.profile, snapshot="old"))
        self.assertEqual((old[0], new[0]), (409, 409))
        self.assertEqual(set(old[1]), set(new[1]))

    def test_combination_routes_registered_in_canonical_openapi(self):
        import json
        canonical = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))["paths"]
        candidate = json.loads((ROOT / "contracts/api/combination-openapi-candidate.json").read_text(encoding="utf-8"))["paths"]
        for route in ("/api/v1/operations", "/api/v1/interaction-cases", "/api/v1/interaction-matrix"):
            self.assertIn(route, canonical)
            self.assertIn(route, candidate)


if __name__ == "__main__":
    unittest.main()
