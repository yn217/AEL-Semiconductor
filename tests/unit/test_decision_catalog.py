from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from combination_catalog import CombinationCatalog, check_bundle
from decision_catalog import candidate_page, validate_table
from decision_table import DecisionTablePreview
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_combination_catalog import fixture


def table_fixture():
    model, entries, _, _ = fixture()
    anchor = ["ANC-REQ-007"]
    location = lambda symbol: dict(componentRef="COMP-FIFO", instancePath=["top"], symbol=symbol)
    table = dict(schemaVersion=1, kind="DecisionTable", id="DT-FIFO", title="FIFO",
                 revision=1, lifecycle="approved", owner="fixture", profileId="default",
                 baseSnapshotId=model.snapshot_id, sourceAnchorRefs=anchor, componentRef="COMP-FIFO",
                 instancePath=["top"], domainConstraints=[],
                 axes=[dict(id="AX", label="Reset", observable=location("rst_n"), domainRef="CLK-FIFO",
                            phase="pre", partitionBasis="Manual", sourceAnchorRefs=anchor,
                            partitions=[dict(id=p, label=p, predicateText=p, sourceAnchorRefs=anchor)
                                        for p in ("LOW", "HIGH")])],
                 outputs=[dict(id="OUT", label="Accept", observable=location("rd_accept"),
                               domainRef="CLK-FIFO", phase="sample", valueDomain="0..8", sourceAnchorRefs=anchor)],
                 rules=[dict(id="RULE", selector={"AX": ["LOW"]}, priority=None, priorityAnchorRefs=[],
                             sourceAnchorRefs=anchor, expectations={"OUT": dict(kind="literal",
                             value=dict(type="integer", value="0"), sourceAnchorRefs=anchor)})])
    return model, entries, table


class DecisionCatalogTest(unittest.TestCase):
    def test_canonical_records_reject_deprecated_dependencies(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from combination_record_validation import check_record
        domain = dict(id='CLK-OLD', kind='DomainDefinition', profileId='default', lifecycle='deprecated')
        model = SimpleNamespace(ref=Mock(return_value=domain), report=Mock(), profiles={'default': {}})
        record = dict(id='RES', kind='ResourceDefinition', profileId='default',
                      domainRef='CLK-OLD', identityAxes=[])
        check_record(model, record)
        model.report.assert_called_once_with('REF-001', 'RES', 'Deprecated reference: CLK-OLD')

    def test_valid_candidate_is_not_approved(self):
        model, entries, table = table_fixture()
        self.assertEqual(validate_table(model, CombinationCatalog(model, entries), table), [])
        result = check_bundle(model, dict(catalog=entries, cases=[], tables=[table]))
        self.assertEqual(result["tables"][0]["caseCount"], "2")
        self.assertEqual(result["tables"][0]["approval"], "not_reviewed")
        page = DecisionTablePreview(table).page(0, 2)
        self.assertEqual([row["cells"][0]["specificationState"] for row in page["rows"]],
                         ["unknown", "needs_review"])

    def test_references_values_and_local_ids_are_checked(self):
        model, entries, original = table_fixture()
        catalog = CombinationCatalog(model, entries)
        mutations = [
            ("unresolved_axes", lambda t: t["axes"][0].update(phase="post", domainRef="MISSING")),
            ("duplicate_partition", lambda t: t["axes"][0]["partitions"].append(deepcopy(t["axes"][0]["partitions"][0]))),
            ("invalid_selector_or_id", lambda t: t["rules"][0]["selector"].update(AX=["MISSING"])),
            ("invalid_expectation_value", lambda t: t["rules"][0]["expectations"]["OUT"]["value"].update(value="9")),
            ("unresolved_anchor", lambda t: t["outputs"][0].update(sourceAnchorRefs=["ANC-MISSING"])),
            ("snapshot_or_profile", lambda t: t.update(baseSnapshotId="old")),
        ]
        for expected, mutate in mutations:
            with self.subTest(expected=expected):
                table = deepcopy(original)
                mutate(table)
                self.assertIn(expected, validate_table(model, catalog, table))

    def test_page_boundaries_and_unapproved_candidates(self):
        _, _, table = table_fixture()
        first = candidate_page(table, 0, 1)
        second = candidate_page(table, int(first["next"]), 1)
        self.assertTrue(first["candidateOnly"])
        self.assertEqual(second["next"], None)
        self.assertNotEqual(first["rows"][0]["id"], second["rows"][0]["id"])
        self.assertEqual(second["rows"][0]["cells"][0]["specificationState"], "needs_review")
        self.assertEqual(candidate_page(table, 2, 1)["rows"], [])
        for start, size in ((3, 1), (-1, 1), (0, 101), (0, 0)):
            with self.assertRaises(ValueError):
                candidate_page(table, start, size)

    def test_cli_pages_use_real_snapshot(self):
        import model_loader
        root = Path(__file__).resolve().parents[2]
        with TemporaryDirectory() as temp:
            project = Path(temp) / "fifo"
            shutil.copytree(root / "examples/sync_fifo", project)
            model = model_loader.load(project)
            _, entries, table = table_fixture()
            anchors = [r["id"] for r in model.by_kind["Anchor"] if r["id"] in model.resolved]
            replacements = {"snap-fixture": model.snapshot_id, "COMP-FIFO": "CMP-FIFO",
                            "ANC-REQ-007": anchors[0], "ANC-REQ-004": anchors[1]}
            def replace(value):
                if isinstance(value, str):
                    return replacements.get(value, value)
                if isinstance(value, list):
                    return [replace(v) for v in value]
                if isinstance(value, dict):
                    return {k: replace(v) for k, v in value.items()}
                return value
            path = project / "analysis" / "structured-tables.json"
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(replace(dict(catalog=entries, cases=[], tables=[table]))), encoding="utf8")
            command = [sys.executable, "-B", str(root / "sael.py"), "--project", str(project),
                       "--format", "json", "combination-check", "--input", "analysis/structured-tables.json",
                       "--table-page", "DT-FIFO", "--size", "1"]
            result = json.loads(subprocess.check_output(command, text=True, encoding="utf8"))["data"]
            self.assertEqual(result["tables"][0]["caseCount"], "2")
            self.assertEqual(result["tablePage"]["next"], "1")
            self.assertTrue(result["tablePage"]["candidateOnly"])
