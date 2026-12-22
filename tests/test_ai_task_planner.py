from copy import deepcopy
from pathlib import Path
import os
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_task_planner as P


def occ(oid, order, tokens=300, group=None, **extra):
    return dict(occurrenceId=oid, order=order, tokens=tokens, groupId=group or f"G-{oid}",
                status="available", version=1, digest=f"d-{oid}", **extra)


def ob(oid, pid, revision=1, **extra):
    return dict(occurrenceId=oid, perspectiveId=pid, revision=revision, **extra)


def base():
    occurrences = [
        occ("OCC-1", 1, requires=[dict(occurrenceId="OCC-RST", reason="RESET_DEFINITION", required=True)]),
        occ("OCC-2", 2),
        occ("OCC-3", 3, requires=[dict(occurrenceId="OCC-HDR", reason="TABLE_HEADER", required=True)]),
        occ("OCC-4", 4, requires=[dict(occurrenceId="OCC-HDR", reason="TABLE_HEADER", required=True)]),
        occ("OCC-RST", 90), occ("OCC-HDR", 91)]
    obligations = [ob(o, p) for o in ("OCC-1", "OCC-2", "OCC-3", "OCC-4") for p in ("PER-1", "PER-2")]
    return dict(projectId="P", snapshotId="S", profileId="default", scopeId="COV-1", occurrences=occurrences,
                obligations=obligations, policy=dict(maxGroupsPerTask=1), model=dict(contextLimit=20000, outputLimit=4000))


def codes(plan):
    return sorted(f["code"] for f in P.check_assignment(plan))


class PlannerTest(unittest.TestCase):
    def test_assignment_matches_expected_and_supplementary_not_counted(self):
        plan = P.plan_tasks(base())
        self.assertEqual(P.check_assignment(plan), [])
        primary = {(e["occurrenceId"], e["perspectiveId"]) for t in plan["tasks"] for e in t["primary"]}
        self.assertEqual(len(primary), 8)
        self.assertNotIn(("OCC-RST", "PER-1"), primary)
        task = next(t for t in plan["tasks"] if t["primary"][0]["occurrenceId"] == "OCC-1")
        self.assertEqual(task["supplementary"][0]["reason"], "RESET_DEFINITION")
        self.assertEqual(task["supplementary"][0]["digest"], "d-OCC-RST")

    def test_deterministic_digest(self):
        a, b = P.plan_tasks(base()), P.plan_tasks(deepcopy(base()))
        self.assertEqual(a["planDigest"], b["planDigest"])
        changed = base()
        changed["obligations"][0]["revision"] = 2
        self.assertNotEqual(a["planDigest"], P.plan_tasks(changed)["planDigest"])

    def test_table_header_duplicated_into_row_tasks(self):
        plan = P.plan_tasks(base())
        for occurrence in ("OCC-3", "OCC-4"):
            task = next(t for t in plan["tasks"] if t["primary"][0]["occurrenceId"] == occurrence)
            self.assertIn("OCC-HDR", [s["occurrenceId"] for s in task["supplementary"]])

    def test_detects_unassigned_duplicate_unknown_version_scope(self):
        plan = P.plan_tasks(base())
        broken = deepcopy(plan)
        broken["tasks"][0]["primary"].pop()
        self.assertIn("UNASSIGNED", codes(broken))
        broken = deepcopy(plan)
        broken["tasks"][1]["primary"].append(dict(broken["tasks"][0]["primary"][0]))
        self.assertIn("DUPLICATE", codes(broken))
        broken = deepcopy(plan)
        broken["tasks"][0]["primary"].append(dict(occurrenceId="OCC-9", perspectiveId="PER-1", perspectiveRevision=1))
        self.assertIn("UNKNOWN_ID", codes(broken))
        broken = deepcopy(plan)
        broken["tasks"][0]["primary"][0]["perspectiveRevision"] = 7
        self.assertIn("VERSION_MISMATCH", codes(broken))
        inputs = base()
        inputs["obligations"][0]["state"] = "valid"
        valid_plan = P.plan_tasks(inputs)
        self.assertEqual(P.check_assignment(valid_plan), [])
        valid_plan["tasks"][0]["primary"].append(dict(occurrenceId="OCC-1", perspectiveId="PER-1", perspectiveRevision=1))
        self.assertIn("OUT_OF_SCOPE", codes(valid_plan))

    def test_independent_passes_are_distinct_from_duplicates(self):
        inputs = base()
        inputs["passes"] = [dict(passId="A", role="primary"), dict(passId="B", role="independent-review")]
        plan = P.plan_tasks(inputs)
        self.assertEqual(P.check_assignment(plan), [])
        self.assertEqual({t["passId"] for t in plan["tasks"]}, {"A", "B"})
        plan["tasks"] = [t for t in plan["tasks"] if t["passId"] != "B"]
        self.assertIn("UNASSIGNED", codes(plan))

    def test_missing_required_context_blocks_not_drops(self):
        inputs = base()
        inputs["occurrences"][4]["status"] = "unavailable"
        plan = P.plan_tasks(inputs)
        task = next(t for t in plan["tasks"] if t["primary"][0]["occurrenceId"] == "OCC-1")
        self.assertEqual((task["status"], task["blockReason"]), ("BLOCKED", "MISSING_REQUIRED_CONTEXT"))
        self.assertEqual(task["missingContext"], ["OCC-RST"])
        self.assertEqual(P.check_assignment(plan), [])

    def test_unparsed_source_and_unknown_boundary_keep_obligations_blocked(self):
        inputs = base()
        inputs["occurrences"][1].update(status="unparsed", blockedReason="UNPARSED")
        inputs["occurrences"][2]["groupId"] = None
        plan = P.plan_tasks(inputs)
        reasons = {t["primary"][0]["occurrenceId"]: t.get("blockReason") for t in plan["tasks"]}
        self.assertEqual(reasons["OCC-2"], "UNPARSED")
        self.assertEqual(reasons["OCC-3"], "BOUNDARY_UNKNOWN")
        self.assertEqual(P.check_assignment(plan), [])

    def test_oversize_group_is_blocked(self):
        inputs = base()
        inputs["occurrences"][1]["tokens"] = 9000
        plan = P.plan_tasks(inputs)
        blocked = [t for t in plan["tasks"] if t["status"] == "BLOCKED"]
        self.assertEqual({t["blockReason"] for t in blocked}, {"OVERSIZE"})
        self.assertEqual(len(blocked), 2)
        self.assertEqual(P.check_assignment(plan), [])

    def test_group_stays_together_and_perspectives_split_on_output_budget(self):
        inputs = base()
        inputs["policy"] = dict(maxGroupsPerTask=3, outputTokensPerObligation=1000)
        inputs["model"] = dict(contextLimit=20000, outputLimit=2000)
        plan = P.plan_tasks(inputs)
        self.assertEqual(P.check_assignment(plan), [])
        for task in plan["tasks"]:
            self.assertLessEqual(task["budget"]["outputTokensReserve"], 2000)
        self.assertTrue(all(len({e["occurrenceId"] for e in t["primary"]}) <= 2 for t in plan["tasks"]))

    def test_unknown_model_is_conservative(self):
        inputs = base()
        del inputs["model"]
        plan = P.plan_tasks(inputs)
        self.assertEqual(plan["model"], P.CONSERVATIVE_MODEL)
        self.assertEqual(plan["diagnostics"][0]["code"], "MODEL_CAPABILITY_UNKNOWN")

    def test_context_cycle_and_depth_diagnostics(self):
        inputs = base()
        inputs["occurrences"][4]["requires"] = [dict(occurrenceId="OCC-1", reason="LOOP", required=False)]
        plan = P.plan_tasks(inputs)
        task = next(t for t in plan["tasks"] if t["primary"][0]["occurrenceId"] == "OCC-1")
        self.assertIn("CONTEXT_CYCLE", [d["code"] for d in task["diagnostics"]])

    def test_dependency_cycle_detected_and_blocked(self):
        inputs = base()
        inputs["occurrences"][0]["dependsOn"] = ["OCC-2"]
        inputs["occurrences"][1]["dependsOn"] = ["OCC-1"]
        plan = P.plan_tasks(inputs)
        self.assertIn("DEPENDENCY_CYCLE", [d["code"] for d in plan["diagnostics"]])
        self.assertEqual({t["blockReason"] for t in plan["tasks"] if t["status"] == "BLOCKED"}, {"DEPENDENCY_CYCLE"})
        inputs["occurrences"][1]["dependsOn"] = []
        plan = P.plan_tasks(inputs)
        self.assertEqual([d for d in plan["diagnostics"] if d["code"] == "DEPENDENCY_CYCLE"], [])
        t1 = next(t for t in plan["tasks"] if t["primary"][0]["occurrenceId"] == "OCC-1")
        self.assertTrue(t1["dependencies"])

    def test_resplit_union_equals_parent_remaining(self):
        inputs = base()
        inputs["policy"] = dict(maxGroupsPerTask=3)
        plan = P.plan_tasks(inputs)
        parent = max(plan["tasks"], key=lambda t: len(t["primary"]))
        self.assertGreater(len(parent["primary"]), 2)
        done = [(parent["primary"][0]["occurrenceId"], parent["primary"][0]["perspectiveId"])]
        children = P.resplit_task(plan, parent["taskId"], "OUTPUT_TRUNCATED", done, inputs["occurrences"])
        self.assertEqual(parent["status"], "SUPERSEDED")
        self.assertGreater(len(children), 1)
        self.assertTrue(all(c["parentTaskId"] == parent["taskId"] and c["splitDepth"] == 1 for c in children))
        got = sorted((e["occurrenceId"], e["perspectiveId"]) for c in children for e in c["primary"])
        want = sorted((e["occurrenceId"], e["perspectiveId"]) for e in parent["primary"]
                      if (e["occurrenceId"], e["perspectiveId"]) not in done)
        self.assertEqual(got, want)
        self.assertEqual([f for f in P.check_assignment(plan) if f["code"] != "UNASSIGNED"], [])

    def test_resplit_limits_block_instead_of_looping(self):
        inputs = base()
        plan = P.plan_tasks(inputs)
        single = plan["tasks"][0]
        single["primary"] = single["primary"][:1]
        children = P.resplit_task(plan, single["taskId"], "BUDGET_EXCEEDED", [], inputs["occurrences"])
        self.assertEqual([(c["status"], c["blockReason"]) for c in children], [("BLOCKED", "MIN_UNIT")])
        with self.assertRaises(ValueError):
            P.resplit_task(plan, plan["tasks"][1]["taskId"], "CANCELLED", [], inputs["occurrences"])
        with self.assertRaises(ValueError):
            P.resplit_task(plan, single["taskId"], "BUDGET_EXCEEDED", [], inputs["occurrences"])

    def test_source_change_marks_stale_and_blocks_save(self):
        plan = P.plan_tasks(base())
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plan.json")
            with self.assertRaises(P.PlanConflict):
                P.save_plan(path, plan, "other-digest")
            self.assertFalse(os.path.exists(path))
            self.assertTrue(P.mark_stale(plan, "other-digest"))
            self.assertEqual({t["status"] for t in plan["tasks"]}, {"STALE"})
            with self.assertRaises(P.PlanConflict):
                P.save_plan(path, plan, plan["scopeDigest"])

    def test_save_load_and_concurrent_conflicts(self):
        plan = P.plan_tasks(base())
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "plan.json")
            P.save_plan(path, plan, plan["scopeDigest"])
            self.assertEqual(P.load_plan(path)["planDigest"], plan["planDigest"])
            with self.assertRaises(P.PlanConflict):
                P.save_plan(path, plan, plan["scopeDigest"])
            P.save_plan(path, plan, plan["scopeDigest"], replaces=plan["planDigest"])
            open(path + ".lock", "w").close()
            with self.assertRaises(P.PlanConflict):
                P.save_plan(path, plan, plan["scopeDigest"], replaces=plan["planDigest"])
            os.unlink(path + ".lock")
            with open(path, "a", encoding="utf-8") as f:
                f.write(" ")
            self.assertEqual(P.load_plan(path)["planDigest"], plan["planDigest"])
            data = Path(path).read_text(encoding="utf-8").replace("COV-1", "COV-2")
            Path(path).write_text(data, encoding="utf-8")
            with self.assertRaises(ValueError):
                P.load_plan(path)

    def test_invalid_inputs(self):
        inputs = base()
        inputs["obligations"].append(dict(inputs["obligations"][0]))
        with self.assertRaises(ValueError):
            P.plan_tasks(inputs)
        inputs = base()
        inputs["obligations"].append(ob("OCC-X", "PER-1"))
        with self.assertRaises(ValueError):
            P.plan_tasks(inputs)
        inputs = base()
        inputs["policy"] = dict(maxPrimaryTokens=0)
        with self.assertRaises(ValueError):
            P.plan_tasks(inputs)


if __name__ == "__main__":
    unittest.main()
