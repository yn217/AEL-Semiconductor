import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
import combination_read_api as api
import canonical_combination_read as canonical
import model_loader

ROOT = Path(__file__).resolve().parents[2]


class CanonicalCombinationReadTest(unittest.TestCase):
    def test_interaction_index_does_not_survive_model_replacement(self):
        import interaction_preview
        view = SimpleNamespace(model=object())
        first, second, legacy = ("first",), ("second",), tuple(range(5))
        with patch.object(canonical, "interactions", side_effect=[first, second, None]) as build, \
             patch.object(interaction_preview, "load_interaction", return_value=legacy):
            self.assertIs(api._interaction(view), first)
            self.assertIs(api._interaction(view), first)
            view.model = object()
            self.assertIs(api._interaction(view), second)
            view.model = object()
            self.assertEqual(api._interaction(view), legacy)
            self.assertEqual(api._interaction(view), legacy)
            self.assertEqual(build.call_count, 3)

    def test_only_resolved_specification_anchors_can_support_expectations(self):
        from types import SimpleNamespace
        model = SimpleNamespace(resolved={"A-SPEC", "A-RTL", "A-MISSING"}, records={
            "A-SPEC": dict(kind="Anchor", artifact="SPEC"),
            "A-RTL": dict(kind="Anchor", artifact="RTL"),
            "SPEC": dict(kind="Artifact", artifactKind="spec"),
            "RTL": dict(kind="Artifact", artifactKind="rtl"),
        })
        self.assertEqual(canonical.specification_anchors(model), {"A-SPEC"})

    def test_matrix_relation_summary_reused_per_snapshot_generation(self):
        view = SimpleNamespace(model=object())
        pairs = {('before', 'A', 'B'): {'C'}, ('before', 'B', 'C'): {'C', 'D'}}
        keys, count = api._matrix_keys(view, pairs, 'D1', 'before')
        again, same_count = api._matrix_keys(view, pairs, 'D1', 'before')
        self.assertIs(keys, again)
        self.assertEqual((count, same_count), (2, 2))
        view.model = object()
        rebuilt, _ = api._matrix_keys(view, pairs, 'D1', 'before')
        self.assertIsNot(keys, rebuilt)

    def test_matrix_evaluates_only_requested_page_cases(self):
        import interaction_preview as preview
        cases = {f'C{i}': dict(expectations=[dict(expectation=dict(sourceAnchorRefs=['A']))]) for i in range(1000)}
        pairs = {('before', f'OP-{i:04}', 'OP-Z'): {f'C{i}'} for i in range(1000)}
        model = SimpleNamespace(profile='default')
        view = SimpleNamespace(model=model, snapshot='S', key=b'test')
        index = SimpleNamespace(operations=['OP-Z'])
        with patch.object(api, '_interaction', return_value=({'canonical': True}, cases, pairs, 'D', index)), \
             patch.object(canonical, 'specification_anchors', return_value={'A'}), \
             patch.object(canonical, 'gap_codes', return_value=['unknown']) as gaps, \
             patch.object(preview, 'case_plan', return_value=({'state': 'unplanned'}, set(), {})) as plan:
            page, cursor, _ = api._matrix(view, dict(relationKind='before', limit='1'))
        self.assertEqual((page['uniqueCaseCount'], page['totalCells']), ('1000', '1000'))
        self.assertEqual((page['cells'][0]['unknownCount'], page['cells'][0]['unplannedCount']), ('1', '1'))
        self.assertIsNotNone(cursor)
        self.assertEqual((gaps.call_count, plan.call_count), (1, 1))

    def test_canonical_plan_counts_only_explicit_approved_links(self):
        import interaction_preview as preview
        trace = {'to': {'id': 'VP-1', 'fieldId': 'CP-1'}}
        index = ({'A': {'R-1'}}, {'R-1': [(trace, 'approved')]}, {'VP-1': {}}, {})
        case = dict(expectations=[dict(expectation=dict(sourceAnchorRefs=['A']))])
        with patch.object(preview, '_status_index', return_value=index):
            plan, required, _ = preview.case_plan(None, case)
        self.assertEqual((plan['state'], required), ('planned', {('VP-1', 'CP-1')}))
        index[1]['R-1'] = [(trace, 'proposed')]
        with patch.object(preview, '_status_index', return_value=index):
            self.assertEqual(preview.case_plan(None, case)[0]['state'], 'planned_candidate')
        case['expectations'][0]['expectation']['sourceAnchorRefs'] = ['OTHER']
        with patch.object(preview, '_status_index', return_value=index):
            self.assertEqual(preview.case_plan(None, case)[0]['state'], 'no_requirement')

    def test_gap_codes_keep_absence_basis_and_conflict_distinct(self):
        def expectation(kind, anchors, value=None):
            e = dict(kind=kind, sourceAnchorRefs=anchors)
            if value is not None:
                e['value'] = value
            return dict(stepRef='S', phase='sample', observable='ready', expectation=e)

        def codes(*items):
            return canonical.gap_codes(dict(expectations=items), {'A'})

        self.assertEqual(codes(), ['no_expectation'])
        self.assertEqual(codes(expectation('literal', ['missing'], 0)), ['basis_unconfirmed'])
        self.assertEqual(codes(expectation('literal', ['A'], 0), expectation('literal', ['A'], 1)), ['conflict'])
        self.assertEqual(codes(expectation('unknown', ['A'])), ['unknown'])
        self.assertEqual(codes(expectation('literal', ['A'], 0)), [])

    def test_snapshot_reuses_compiled_tables_and_rebuilds_for_new_model(self):
        cases = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))["cases"]
        table = next(c["record"] for c in cases if c["valid"] and c["record"]["kind"] == "DecisionTable")

        def model():
            return SimpleNamespace(by_kind={"DecisionTable": [table]}, profile="default", snapshot_id="S",
                                   reviews={}, resolved=set(), records={}, anchor_spans={})

        view = SimpleNamespace(model=model(), snapshot="S", key=b"test")
        with patch.object(canonical, "table", wraps=canonical.table) as compile_table:
            for _ in range(2):
                api._require_table(view, table["id"])
            self.assertEqual(compile_table.call_count, 1)
            view.model = model()
            api._require_table(view, table["id"])
            self.assertEqual(compile_table.call_count, 2)
            for _ in range(2):
                self.assertIsNone(api._canonical_table(view, "MISSING"))
            self.assertEqual(compile_table.call_count, 2)

    def test_decision_expectation_anchors_must_resolve_as_anchors(self):
        cases = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))["cases"]
        table = next(c["record"] for c in cases if c["valid"] and c["record"]["kind"] == "DecisionTable")
        table["lifecycle"] = "approved"
        rule = table["rules"][0]
        expectation = next(iter(rule["expectations"].values()))
        expectation["sourceAnchorRefs"] = ["REQ-NOT-ANCHOR"]
        refs = []
        loader = SimpleNamespace(profiles={"default": {}}, ref=lambda rid, aid, kind: refs.append((aid, kind)),
                                 report=lambda *args, **kwargs: None)
        model_loader.Model.check_decision_table(loader, table)
        self.assertIn(("REQ-NOT-ANCHOR", "Anchor"), refs)
        resolved = set(ref for ref, kind in refs if kind == "Anchor") - {"REQ-NOT-ANCHOR"}
        model = SimpleNamespace(by_kind={"DecisionTable": [table]}, profile="default",
                                reviews={table["id"]: {"decision": "approved"}}, resolved=resolved, records={})
        _, preview, _ = canonical.table(model, table["id"])
        self.assertNotIn(rule["id"], preview.verified)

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
