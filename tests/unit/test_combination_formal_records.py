import copy
import json
from pathlib import Path
import unittest

import model_loader
from combination_record_validation import check_record
from interaction_cases import classify_interaction_pairs, validate_interaction

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))["cases"]


class Records:
    def __init__(self, records):
        self.records = {r["id"]: r for r in records}
        self.profiles = {}
        self.errors = []

    def ref(self, owner, target, kind):
        obj = self.records.get(target)
        if not obj or obj["kind"] != kind:
            self.errors.append(("REF-001", target))
            return None
        return obj

    def report(self, rule, owner, message):
        self.errors.append((rule, message))


class FormalCombinationTest(unittest.TestCase):
    def test_resource_coordinates_and_obligation_profile_are_checked(self):
        records = [copy.deepcopy(c["record"]) for c in CASES if c["valid"]
                   and c["record"]["kind"] in {"DomainDefinition", "ResourceDefinition", "OperationDefinition", "InteractionCase"}]
        case = next(r for r in records if r["kind"] == "InteractionCase")
        resource = next(r for r in records if r["kind"] == "ResourceDefinition")
        resource["identityAxes"] = [dict(id="BANK", values=["0", "1"])]
        case["expectations"][0]["obligationRefs"] = ["OB-OTHER"]
        records.append(dict(id="OB-OTHER", kind="VerificationObligation", profileId="other"))
        model = Records(records)
        model.profiles = {"default": {}}
        check_record(model, case)
        messages = [message for _, message in model.errors]
        self.assertTrue(any("resource coordinates" in message for message in messages))
        self.assertIn("Incompatible profile: OB-OTHER", messages)
        case["resourceBindings"][0]["coordinates"] = {"BANK": "2"}
        model.errors.clear()
        check_record(model, case)
        self.assertTrue(any("resource coordinates" in message for _, message in model.errors))
        case["resourceBindings"][0]["coordinates"] = {"BANK": "1"}
        model.errors.clear()
        check_record(model, case)
        self.assertFalse(any("resource coordinates" in message for _, message in model.errors))

    def test_unused_step_and_condition_must_share_case_domain(self):
        from interaction_cases import validate_interaction
        records = [copy.deepcopy(c["record"]) for c in CASES if c["valid"]]
        case = next(r for r in records if r["kind"] == "InteractionCase")
        ops = {r["id"]: r for r in records if r["kind"] == "OperationDefinition"}
        case["steps"].append(dict(id="UNUSED", edge=999, domainRef="OTHER", stimuli={}))
        with self.assertRaisesRegex(ValueError, "Step domain"):
            validate_interaction(case, ops)
        case["steps"].pop()
        case["initialConditions"].append(dict(domainRef="OTHER"))
        with self.assertRaisesRegex(ValueError, "Initial condition domain"):
            validate_interaction(case, ops)

    def test_distinct_labels_cannot_name_the_same_coordinate(self):
        records = [copy.deepcopy(c["record"]) for c in CASES if c["valid"]]
        case = next(r for r in records if r["kind"] == "InteractionCase")
        ops = {r["id"]: r for r in records if r["kind"] == "OperationDefinition"}
        binding = case["resourceBindings"][0]
        binding["coordinates"] = {"BANK": "0"}
        case["resourceBindings"].append(dict(binding, label="SECOND"))
        case["resourceRelations"].append(dict(kind="distinct", leftLabel=binding["label"], rightLabel="SECOND"))
        with self.assertRaisesRegex(ValueError, "Conflicting resource"):
            validate_interaction(case, ops)

    def test_interaction_observable_component_must_be_available(self):
        case = copy.deepcopy(next(c["record"] for c in CASES if c["valid"] and c["record"]["kind"] == "InteractionCase"))
        case["expectations"][0]["observable"]["componentRef"] = "COMP-OTHER"
        model = Records([dict(id="COMP-OTHER", kind="Component", profiles=["other"], lifecycle="draft")])
        model.profiles = {"default": {}}
        check_record(model, case)
        self.assertIn(("REF-001", "Component unavailable for profile: COMP-OTHER"), model.errors)

    def test_promoted_schema_accepts_only_valid_cases(self):
        kinds = {"OperationDefinition", "InteractionCase", "DomainDefinition", "ResourceDefinition"}
        for case in CASES:
            if case["record"]["kind"] not in kinds:
                continue
            with self.subTest(case=case["id"]):
                if case["valid"]:
                    model_loader.validate(case["record"])
                else:
                    with self.assertRaises(ValueError):
                        model_loader.validate(case["record"])

    def test_interaction_rejects_wrong_kind_and_domain(self):
        case = copy.deepcopy(next(c["record"] for c in CASES
                                  if c["valid"] and c["record"]["kind"] == "InteractionCase"))
        model = Records([])
        check_record(model, case)
        self.assertTrue(any(rule == "REF-001" for rule, _ in model.errors))
        ops = []
        for occurrence in case["occurrences"]:
            ops.append(dict(id=occurrence["operationId"], kind="OperationDefinition",
                            profileId=case["profileId"],
                            resourceRefs=[],
                            phases=[dict(id=occurrence["phaseId"], domainRef="OTHER")]))
        model = Records(ops)
        check_record(model, case)
        self.assertTrue(any("domain" in str(message).lower() for _, message in model.errors))


OPS = {
    "OP-A": {"phases": [{"id": "PH-A", "domainRef": "CLK"}]},
    "OP-B": {"phases": [{"id": "PH-B", "domainRef": "CLK"}]},
}


def _case(relations, edges=None, o2="S1", e2="S2", e1="S3"):
    edges = edges or {"S0": 0, "S1": 1, "S2": 2, "S3": 3}
    steps = [dict(id=s, edge=e, domainRef="CLK") for s, e in edges.items()]
    occurrences = [
        dict(id="O1", operationId="OP-A", phaseId="PH-A", stepRef="S0", transactionLabel="T1", resourceLabels=[]),
        dict(id="O2", operationId="OP-B", phaseId="PH-B", stepRef=o2, transactionLabel="T2", resourceLabels=[]),
        dict(id="E1", operationId="OP-A", phaseId="PH-A", stepRef=e1, transactionLabel="T1", resourceLabels=[]),
        dict(id="E2", operationId="OP-B", phaseId="PH-B", stepRef=e2, transactionLabel="T2", resourceLabels=[]),
    ]
    return dict(domainRef="CLK", steps=steps, occurrences=occurrences, relations=relations,
                resourceBindings=[], resourceRelations=[], expectations=[])


def _rel(kind, **extra):
    base = dict(kind=kind, domainRef="CLK", sourceAnchorRefs=[], minOffset=0, maxOffset=0)
    base.update(extra)
    return dict(base, **{"from": "O1", "to": "O2"})


class InteractionRelationTest(unittest.TestCase):
    def test_unknown_phase_reference_is_rejected(self):
        case = _case([_rel("same_edge")], o2="S0")
        case["occurrences"][1]["phaseId"] = "PH-MISSING"
        with self.assertRaisesRegex(ValueError, "Unknown occurrence reference"):
            validate_interaction(case, OPS)

    def test_phase_in_other_domain_is_rejected(self):
        ops = {"OP-A": OPS["OP-A"], "OP-B": {"phases": [{"id": "PH-B", "domainRef": "OTHER"}]}}
        with self.assertRaisesRegex(ValueError, "Phase and step domains differ"):
            validate_interaction(_case([_rel("same_edge")], o2="S0"), ops)

    def test_same_edge_accepts_only_equal_edges(self):
        self.assertEqual(validate_interaction(_case([_rel("same_edge")], o2="S0"), OPS)["status"],
                         "structurally_valid")
        with self.assertRaisesRegex(ValueError, "same-edge"):
            validate_interaction(_case([_rel("same_edge")]), OPS)

    def test_before_requires_delta_within_offsets(self):
        self.assertEqual(validate_interaction(_case([_rel("before", minOffset=1, maxOffset=2)]), OPS)["status"],
                         "structurally_valid")
        with self.assertRaisesRegex(ValueError, "before offset"):
            validate_interaction(_case([_rel("before", minOffset=1, maxOffset=1)], o2="S2"), OPS)

    def test_during_and_interrupted_by_require_second_inside_interval(self):
        for kind in ("during", "interrupted_by"):
            with self.subTest(kind=kind):
                rel = _rel(kind, fromEnd="E1", toEnd="E2")
                self.assertEqual(validate_interaction(_case([rel]), OPS)["status"], "structurally_valid")
                outside = _case([rel], edges={"S0": 0, "S1": 4, "S2": 5, "S3": 3})
                with self.assertRaisesRegex(ValueError, "outside the first interval"):
                    validate_interaction(outside, OPS)

    def test_overlap_requires_intersecting_intervals(self):
        rel = _rel("overlap", fromEnd="E1", toEnd="E2")
        self.assertEqual(validate_interaction(_case([rel]), OPS)["status"], "structurally_valid")
        disjoint = _case([rel], edges={"S0": 0, "S1": 4, "S2": 5, "S3": 3})
        with self.assertRaisesRegex(ValueError, "do not overlap"):
            validate_interaction(disjoint, OPS)

    def test_missing_interval_end_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Missing interval end"):
            validate_interaction(_case([_rel("during", fromEnd="E1")]), OPS)

    def test_three_or_more_occurrences_are_expanded_as_unexpanded(self):
        case = _case([_rel("before", minOffset=1, maxOffset=2)])
        result = classify_interaction_pairs(case, OPS)
        self.assertEqual(result["expansion"], "three_or_more_unexpanded")
        self.assertEqual(len(result["pairs"]), 6)
        self.assertFalse(result["behaviorVerified"])
