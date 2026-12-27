from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from combination_catalog import CombinationCatalog, check_bundle, literal_fits


def fixture():
    vectors = json.loads((ROOT / "tests/contracts/combination-identity-vectors.json").read_text("utf8"))
    vector = next(v for v in vectors["cases"] if v["id"] == "VEC-IC-01")
    record = deepcopy(vector["record"])
    entries = deepcopy(vector["operations"] + vector["resources"])
    common = dict(schemaVersion=1, title="Fixture", revision=1, lifecycle="draft", owner="fixture",
                  profileId="default", baseSnapshotId="snap-fixture", sourceAnchorRefs=["ANC-REQ-007"])
    location = lambda symbol: dict(componentRef="COMP-FIFO", instancePath=["top"], symbol=symbol)
    entries.append(dict(common, id="CLK-FIFO", kind="DomainDefinition", componentRef="COMP-FIFO",
                        instancePath=["top"], clock=location("clk"), edge="posedge", clockKind="root", resetRefs=[]))
    for i, symbol in enumerate(("clk", "occupancy", "rst_n", "wr_en", "rd_en", "wr_accept", "rd_accept")):
        role = "input" if symbol in ("clk", "rst_n", "wr_en", "rd_en") else "internal"
        entries.append(dict(common, id=f"OBS-{i}", kind="ObservableDefinition", location=location(symbol),
                            domainRef="CLK-FIFO", role=role, allowedPhases=["pre", "sample", "post"],
                            valueType=dict(kind="integer", minimum="0", maximum="8")))
    anchors = {"ANC-REQ-007", "ANC-REQ-004"}
    model = SimpleNamespace(profile="default", snapshot_id="snap-fixture", resolved=anchors,
                            records={**{a: {"kind": "Anchor"} for a in anchors},
                                     "COMP-FIFO": {"kind": "Component", "profiles": ["default"]}})
    return model, entries, record, vector["expectedKey"]


class CombinationCatalogTests(unittest.TestCase):
    def test_identity_resolves_only_case_references(self):
        model, entries, record, expected = fixture()
        operation = next(e for e in entries if e['kind'] == 'OperationDefinition')
        entries.extend(dict(deepcopy(operation), id=f'UNUSED-OP-{i}') for i in range(30))
        catalog = CombinationCatalog(model, entries)
        with patch.object(catalog, 'get', wraps=catalog.get) as lookup:
            self.assertEqual(catalog.interaction_identity(model, record), (expected, []))
        self.assertFalse(any(call.args[0].startswith('UNUSED-OP-') for call in lookup.call_args_list))

    def test_resolved_identity_matches_fixed_vector(self):
        model, entries, record, expected = fixture()
        catalog = CombinationCatalog(model, entries)
        self.assertEqual(catalog.errors, {})
        self.assertEqual(catalog.interaction_identity(model, record), (expected, []))

    def test_ambiguous_observable_and_stale_snapshot_invalidate_dependencies(self):
        model, entries, record, _ = fixture()
        duplicate = deepcopy(entries[-1])
        duplicate["id"] = "OBS-DUP"
        entries.append(duplicate)
        catalog = CombinationCatalog(model, entries)
        self.assertEqual(catalog.errors["OBS-DUP"], "ambiguous_location")
        self.assertIsNone(catalog.interaction_identity(model, record)[0])
        entries[0]["baseSnapshotId"] = "old"
        self.assertEqual(CombinationCatalog(model, entries).errors[entries[0]["id"]], "snapshot_or_profile")

    def test_literal_types_and_ranges_are_distinct(self):
        spec = dict(kind="integer", minimum="0", maximum="8")
        self.assertTrue(literal_fits(dict(type="integer", value="0"), spec))
        self.assertFalse(literal_fits(dict(type="integer", value="9"), spec))
        self.assertFalse(literal_fits(dict(type="bool", value=False), spec))
        self.assertFalse(literal_fits(dict(type="bits", value="0x"),
                                      dict(kind="bits", width=2, logicStates=2, signed=False)))
        huge = "9" * 10000
        self.assertTrue(literal_fits(dict(type="integer", value="-" + huge),
                                     dict(kind="integer", minimum="-" + huge, maximum="0")))
        self.assertFalse(literal_fits(dict(type="integer", value=huge), spec))

    def test_unresolved_stimulus_cannot_produce_identity(self):
        model, entries, record, _ = fixture()
        record["steps"][0]["stimuli"][0]["observable"]["symbol"] = "not_registered"
        key, issues = CombinationCatalog(model, entries).interaction_identity(model, record)
        self.assertIsNone(key)
        self.assertIn("invalid_stimulus", issues)

    def test_resource_coordinates_override_no_explicit_relation(self):
        model, entries, record, _ = fixture()
        record["resourceBindings"].append(dict(label="OTHER", resourceRef="RES-QUEUE", coordinates={}))
        record["resourceRelations"] = [dict(leftLabel="Q", rightLabel="OTHER", kind="distinct",
                                             sourceAnchorRefs=["ANC-REQ-007"])]
        key, issues = CombinationCatalog(model, entries).interaction_identity(model, record)
        self.assertIsNone(key)
        self.assertIn("resource_identity_conflict", issues)

    def test_conflicting_literals_at_same_observation_are_not_validated(self):
        model, entries, record, expected = fixture()
        duplicate = deepcopy(record["expectations"][0])
        duplicate["id"] = "E-OTHER"
        record["expectations"].append(duplicate)
        catalog = CombinationCatalog(model, entries)
        self.assertEqual(catalog.interaction_identity(model, record), (expected, []))
        duplicate["expectation"]["value"]["value"] = "1"
        key, issues = catalog.interaction_identity(model, record)
        self.assertIsNone(key)
        self.assertIn("conflicting_observation", issues)
        duplicate["phase"] = "post"
        self.assertNotIn("conflicting_observation", catalog.interaction_identity(model, record)[1])

    def test_obligation_from_another_profile_is_not_resolved(self):
        model, entries, record, _ = fixture()
        model.records["OBL-OTHER"] = dict(kind="VerificationObligation", profileId="other")
        record["expectations"][0]["obligationRefs"] = ["OBL-OTHER"]
        key, issues = CombinationCatalog(model, entries).interaction_identity(model, record)
        self.assertIsNone(key)
        self.assertIn("unresolved_obligation", issues)

    def test_bundle_reports_duplicates_without_merging(self):
        model, entries, record, expected = fixture()
        second = deepcopy(record)
        second["id"] = "IC-FIFO-OTHER"
        report = check_bundle(model, dict(catalog=entries, cases=[record, second]))
        self.assertEqual(report["duplicateCandidates"], [sorted([record["id"], second["id"]])])
        self.assertEqual([case["semanticKey"] for case in report["cases"]], [expected, expected])
        self.assertEqual(report["approval"], "not_reviewed")
        with self.assertRaises(ValueError):
            check_bundle(model, dict(catalog=entries, cases=[record, record]))
