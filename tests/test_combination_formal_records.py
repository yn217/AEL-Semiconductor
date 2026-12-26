import copy
import json
from pathlib import Path
import unittest

import model_loader
from combination_record_validation import check_record

ROOT = Path(__file__).resolve().parents[1]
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
