from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from combination_catalog import CombinationCatalog, check_bundle
from decision_catalog import validate_table
from decision_table import DecisionTablePreview
from test_combination_catalog import fixture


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
