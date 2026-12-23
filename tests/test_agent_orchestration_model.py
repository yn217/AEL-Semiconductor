import json, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agent_orchestration_model import ROLES, check_task

CASES = {
    "inventory": (["source_index"], ["source_unit_ledger"], "exclude_source_silently"),
    "author": (["evidence", "chapter_plan"], ["requirement_draft"], "decide_design"),
    "linker": (["requirement", "ir"], ["trace_candidate"], "approve"),
    "planner": (["obligation", "case"], ["pattern_candidate"], "fabricate_expectation"),
    "counter_reviewer": (["source", "target"], ["independent_finding"], "reference_first_conclusion"),
    "integrator": (["candidates_both_sides", "machine_diagnostic"], ["integration_proposal"], "drop_one_sided_finding_silently"),
    "validator": (["type", "reference", "revision"], ["deterministic_diagnostic"], "fake_semantic_assurance"),
}


class RoleContract(unittest.TestCase):
    def test_eight_roles(self):
        self.assertEqual(len(ROLES), 8)
        schema = json.loads((ROOT / "contracts/schemas/agent-orchestration-candidate.schema.json").read_text("utf-8"))
        self.assertEqual(set(schema["properties"]["role"]["enum"]), set(ROLES))

    def test_normal_and_forbidden(self):
        for role, (i, o, bad) in CASES.items():
            self.assertEqual(check_task({"role": role, "inputs": i, "outputs": o})["status"], "ok", role)
            r = check_task({"role": role, "inputs": i, "outputs": o, "actions": [bad]})
            self.assertEqual(r["status"], "rejected", role)
            self.assertIn("forbidden-action:" + bad, r["reasons"])

    def test_wrong_input_output(self):
        self.assertEqual(check_task({"role": "author", "inputs": ["ir"]})["status"], "rejected")
        self.assertEqual(check_task({"role": "planner", "outputs": ["review"]})["status"], "rejected")

    def test_counter_reviewer_independence(self):
        r = check_task({"role": "counter_reviewer", "inputs": ["source", "first_conclusion"]})
        self.assertEqual(r["status"], "rejected")
        self.assertIn("first-result-reference", r["reasons"])

    def test_only_human_approves(self):
        self.assertEqual(check_task({"role": "validator", "actions": ["approve"]})["status"], "rejected")
        self.assertEqual(check_task({"role": "human", "actions": ["approve"]})["status"], "unknown")

    def test_unknown_not_confirmed(self):
        for t in ({"role": "ghost"}, {}, None, {"role": 3}):
            self.assertEqual(check_task(t)["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
