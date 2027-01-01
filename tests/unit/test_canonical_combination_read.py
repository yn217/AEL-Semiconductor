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
    def test_missing_conflicting_and_unverified_priority_are_distinct(self):
        value = lambda n: dict(kind='literal', value=dict(type='integer', value=str(n)), sourceAnchorRefs=['A'])
        rules = [dict(id='R1', selector={'X': ['P1']}, expectations={'Y': value(0)},
                      sourceAnchorRefs=['A'], priority=1, priorityAnchorRefs=['A']),
                 dict(id='R2', selector={'X': ['P1']}, expectations={'Y': value(1)},
                      sourceAnchorRefs=['A'], priority=2, priorityAnchorRefs=['UNRESOLVED'])]
        table = dict(id='DT-1', profileId='P', lifecycle='approved',
                     axes=[dict(id='X', partitions=[dict(id='P0'), dict(id='P1')])],
                     outputs=[dict(id='Y')], rules=rules)
        model = SimpleNamespace(profile='P', by_kind={'DecisionTable': [table]},
            reviews={'DT-1': dict(decision='approved')}, resolved={'A'},
            records={'A': dict(kind='Anchor', artifact='S'), 'S': dict(kind='Artifact', artifactKind='spec')})
        _, preview, before = canonical.table(model, 'DT-1')
        self.assertEqual(preview.cell_at({'X': 'P0'}, 'Y')['specificationState'], 'unknown')
        conflict = preview.cell_at({'X': 'P1'}, 'Y')
        self.assertEqual(conflict['gapKind'], 'conflict')
        self.assertEqual(conflict['unverifiedRuleIds'], [])
        rules[1]['priorityAnchorRefs'] = ['A']
        _, preview, after = canonical.table(model, 'DT-1')
        self.assertNotEqual(before, after)
        self.assertEqual(preview.cell_at({'X': 'P1'}, 'Y')['expectationCandidates'][0]['value']['value'], '1')

    def test_gap_review_uses_registered_records_and_keeps_unknown_separate(self):
        from sael.combination import interaction_preview as preview, interaction_view
        model = SimpleNamespace(profile='default', snapshot_id='S', resolved={'A-SPEC', 'A-RTL'},
            anchor_spans={'A-SPEC': {}, 'A-RTL': {}}, records={
                'A-SPEC': dict(kind='Anchor', artifact='SPEC'), 'A-RTL': dict(kind='Anchor', artifact='RTL'),
                'SPEC': dict(artifactKind='spec'), 'RTL': dict(artifactKind='rtl')})
        def expectation(key, kind, anchor):
            spec = dict(kind=kind, sourceAnchorRefs=[anchor], reason='pending')
            return dict(id=key, stepRef='S0', phase='sample', observable='q', value=None,
                        sourceAnchorRefs=[anchor], typedExpectation=spec, observableRef=dict(symbol='q'))
        case = dict(id='IC-1', kind='InteractionCase', steps=[dict(id='S0', domainRef='CLK', edge=0)],
                    expectations=[expectation('E1', 'unknown', 'A-SPEC'),
                                  expectation('E2', 'undefined', 'A-RTL')])
        with patch.object(interaction_view, 'registered_interactions', return_value=({}, {'IC-1': case}, {}, 'D')), \
             patch.object(preview, 'load_interaction', side_effect=AssertionError('legacy source used')):
            gaps = preview.gap_candidates(model)
            self.assertEqual({g['group'] for g in gaps}, {'unknown', 'undefined', 'basis_unconfirmed'})
            self.assertTrue(all(g['interactionDigest'] == 'D' and g['reviewState'] == 'candidate' for g in gaps))
            self.assertEqual(preview.interaction_observation(model, 'IC-1', 'E1')[1], 'D')
        a, b = expectation('L1', 'literal', 'A-SPEC'), expectation('L2', 'literal', 'A-SPEC')
        a['typedExpectation']['value'] = dict(type='integer', value='0')
        b['typedExpectation']['value'] = dict(type='integer', value='1')
        b['observableRef'] = dict(symbol='q', instancePath=['other'])
        case['expectations'] = [a, b]
        self.assertFalse(preview.interaction_findings(model, case))
        b['observableRef'] = a['observableRef']
        self.assertEqual(preview.interaction_findings(model, case)[0]['code'], 'conflicting_literals')

    def test_decision_viewer_uses_registered_tables_without_candidate_file(self):
        import copy
        import combination_preview as preview
        from sael.combination import canonical_combination_read as formal
        cases = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))["cases"]
        first = copy.deepcopy(next(c["record"] for c in cases if c["valid"] and c["record"]["kind"] == "DecisionTable"))
        second = copy.deepcopy(first)
        second["id"] = "DT-SECOND"
        first["lifecycle"] = "approved"
        anchor = first["rules"][0]["sourceAnchorRefs"][0]
        refs = {anchor} | {a for r in first["rules"] for v in r["expectations"].values() for a in v["sourceAnchorRefs"]}
        records = {a: dict(kind="Anchor", artifact="SPEC") for a in refs}
        records["SPEC"] = dict(kind="Artifact", artifactKind="spec")
        model = SimpleNamespace(by_kind={"DecisionTable": [first, second]}, profile=first["profileId"],
            snapshot_id="S", reviews={first["id"]: {"decision": "approved"}}, records=records,
            resolved=refs, anchor_spans={a: dict(startLine=1) for a in refs}, config={"projectId": "P"})
        with patch.object(preview, "related_links", return_value={}), patch.object(preview, "related_patterns", return_value={}), \
             patch.object(formal, "table", wraps=formal.table) as compile_table:
            page = preview.decision_page(model, 0, 1, table_id=first["id"])
            preview.decision_page(model, 0, 1, table_id=first["id"])
            other = preview.decision_page(model, 0, 1, table_id=second["id"])
            self.assertEqual(compile_table.call_count, 2)
        self.assertEqual(page["sourceKind"], "canonical")
        self.assertEqual(other["tableId"], "DT-SECOND")
        self.assertNotEqual(page["previewDigest"], other["previewDigest"])
        self.assertTrue(any(b["reviewed"] for row in page["rows"] for cell in row["cells"] for b in cell["candidateBasis"]))
        self.assertFalse(any(b["reviewed"] for row in other["rows"] for cell in row["cells"] for b in cell["candidateBasis"]))
        with self.assertRaises(ValueError):
            preview.decision_page(model, table_id="DT-UNKNOWN")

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
