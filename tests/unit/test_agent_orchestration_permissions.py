import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from jsonschema import Draft202012Validator
from sael.ai.agent_orchestration_model import ROLES, check_task, validate_context


class RolePermissionTests(unittest.TestCase):
    def test_all_roles_deny_execution_and_canonical_write(self):
        for role in ROLES:
            for action in ("shell", "canonical_write", "external_exec"):
                with self.subTest(role=role, action=action):
                    result = check_task(dict(role=role, actions=[action]))
                    self.assertEqual(result["status"], "rejected")
                    self.assertIn("forbidden-action:" + action, result["reasons"])

    def test_cross_role_actions_and_unknown_permissions(self):
        self.assertEqual(check_task(dict(role="planner", actions=["decide_design"]))["status"], "rejected")
        self.assertEqual(check_task(dict(role="author", actions=["invented_action"]))["status"], "unknown")
        self.assertEqual(check_task(dict(role="human", actions=["approve"]))["status"], "unknown")
        self.assertEqual(check_task(dict(role="planner", actions=["approve"]))["status"], "rejected")
        self.assertEqual(check_task(dict(role="validator", outputs=["deterministic_diagnostic"]))["status"], "ok")

    def test_manifest_requires_structured_references_and_current_basis(self):
        task = SimpleNamespace(role="counter_reviewer", contextManifestRef="ctx", targetKey="T", inputDigest="D")
        manifest = dict(id="ctx", targetKey="T", inputDigest="D",
                        inputs={"source": ["A"], "target": ["T"]}, outputs=["independent_finding"])
        self.assertEqual(validate_context(task, manifest)["status"], "ok")
        for change in (dict(inputs={"source": "A"}), dict(inputs={"source": [None]}),
                       dict(inputs={"first_conclusion": ["G"]}), dict(inputDigest="old"),
                       dict(targetKey="other"), dict(id="other"), dict(actions=["shell"])):
            with self.subTest(change=change):
                self.assertEqual(validate_context(task, dict(manifest, **change))["status"], "rejected")
        self.assertEqual(validate_context(task, None)["status"], "rejected")

    def test_candidate_schema_rejects_duplicate_and_empty_fields(self):
        root = Path(__file__).resolve().parents[2]
        schema = json.loads((root / "contracts/schemas/agent-orchestration-candidate.schema.json").read_text("utf8"))
        validator = Draft202012Validator(schema)
        self.assertTrue(validator.is_valid(dict(role="author", inputs=["evidence"], outputs=["requirement_draft"])))
        self.assertFalse(validator.is_valid(dict(role="author", actions=["", ""])))
        self.assertFalse(validator.is_valid(dict(role="invented")))


if __name__ == "__main__":
    unittest.main()
