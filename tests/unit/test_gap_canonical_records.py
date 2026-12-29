import copy
import json
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory

import model_loader
from gap_record import check_canonical
from gap_approval import authorize_local
from gap_policy_fixture import install_gap_policy

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf8"))["cases"]


class GapCanonicalTest(unittest.TestCase):
    def test_local_grants_fail_closed(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(PermissionError):
                authorize_local(root, "reviewer", "confirm")
            install_gap_policy(root)
            self.assertTrue(authorize_local(root, "reviewer", "confirm"))
            for actor, action in (("unknown", "confirm"), ("reviewer", "publish"), ("AI", "confirm")):
                with self.assertRaises(PermissionError):
                    authorize_local(root, actor, action)

    def test_schema_accepts_gap_and_action_and_rejects_invalid_types(self):
        for kind in ("GapRecord", "GapAction"):
            record = copy.deepcopy(next(c["record"] for c in CASES if c["valid"] and c["record"]["kind"] == kind))
            model_loader.validate(record)
            record["revision"] = "1"
            with self.assertRaises(ValueError):
                model_loader.validate(record)

    def test_decision_target_requires_all_axes_and_same_profile(self):
        gap = copy.deepcopy(next(c["record"] for c in CASES if c["valid"] and c["record"]["kind"] == "GapRecord"))
        target = next(t for t in gap["targets"] if t["kind"] == "decision_cell")
        table = dict(profileId=gap["profileId"], axes=[dict(id="A", partitions=[dict(id="P")]),
                     dict(id="B", partitions=[dict(id="Q")])], outputs=[dict(id="O")])
        target.update(outputId="O", selections={"A": "P"})
        errors = []
        class Model:
            profiles = {gap["profileId"]: {}}
            def ref(self, owner, ref, kind):
                return table if kind == "DecisionTable" else None
            def report(self, rule, owner, message):
                errors.append(message)
        check_canonical(Model(), gap)
        self.assertIn("Unknown decision cell", errors)
        target["selections"]["B"] = "Q"
        errors.clear()
        check_canonical(Model(), gap)
        self.assertNotIn("Unknown decision cell", errors)
        table["profileId"] = "other"
        check_canonical(Model(), gap)
        self.assertIn("Unknown decision cell", errors)

    def test_action_cannot_reference_an_operation(self):
        action = next(c["record"] for c in CASES if c["valid"] and c["record"]["kind"] == "GapAction")
        errors = []

        class Model:
            profiles = {action["profileId"]: {}}

            def ref(self, owner, target, kind):
                if kind == "GapRecord":
                    errors.append(kind)
                return None

            def report(self, rule, owner, message):
                errors.append(rule)

        check_canonical(Model(), action)
        self.assertIn("GapRecord", errors)
