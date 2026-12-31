from copy import deepcopy
from pathlib import Path
import os
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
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
    def test_assignment_rejects_duplicate_identity_records(self):
        plan = P.plan_tasks(base())
        plan['expected'].append(deepcopy(plan['expected'][0]))
        plan['passes'].append(deepcopy(plan['passes'][0]))
        plan['tasks'].append(dict(plan['tasks'][0], status='SUPERSEDED'))
        self.assertTrue({'DUPLICATE_EXPECTED', 'DUPLICATE_PASS_ID', 'DUPLICATE_TASK_ID'} <= set(codes(plan)))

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

    def test_failed_resplit_leaves_original_plan_unchanged(self):
        import copy
        inputs = base()
        plan = P.plan_tasks(inputs)
        parent = plan["tasks"][0]
        before = copy.deepcopy(plan)
        with self.assertRaises((KeyError, ValueError)):
            P.resplit_task(plan, parent["taskId"], "OUTPUT_TRUNCATED", [], [])
        self.assertEqual(plan, before)
        self.assertEqual(parent["status"], before["tasks"][0]["status"])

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


def el(oid, order, etype, tokens=300, **extra):
    return dict(occurrenceId=oid, order=order, tokens=tokens, elementType=etype, status="available",
                version=1, digest=f"d-{oid}", **extra)


def inputs_for(occurrences, perspectives=("PER-1", "PER-2"), primary=None, **extra):
    ids = primary or [o["occurrenceId"] for o in occurrences if not o["occurrenceId"].startswith("AUX")]
    return dict(scopeId="COV-E", occurrences=occurrences, obligations=[ob(i, p) for i in ids for p in perspectives],
                model=dict(contextLimit=40000, outputLimit=8000), **extra)


def primary_ids(task):
    return [e["occurrenceId"] for e in task["primary"]]


class ElementBoundaryTest(unittest.TestCase):
    def test_list_group_derived_and_kept_whole_when_split_by_perspective(self):
        occs = [el(f"L{i}", i, "LIST_ITEM", 1500, unitId="LIST-A") for i in range(1, 4)]
        occs.append(el("P1", 9, "PARAGRAPH", 100))
        plan = P.plan_tasks(inputs_for(occs))
        self.assertEqual(P.check_assignment(plan), [])
        list_tasks = [t for t in plan["tasks"] if "L1" in primary_ids(t)]
        self.assertEqual(len(list_tasks), 2)
        for t in list_tasks:
            self.assertEqual(sorted({i for i in primary_ids(t)}), ["L1", "L2", "L3"])
            self.assertEqual(len({e["perspectiveId"] for e in t["primary"]}), 1)

    def test_list_without_unit_or_unknown_type_is_boundary_unknown(self):
        occs = [el("L1", 1, "LIST_ITEM"), el("S1", 2, "FSM"), el("X1", 3, "WEIRD"), el("N1", 4, None)]
        plan = P.plan_tasks(inputs_for(occs))
        self.assertEqual({t["blockReason"] for t in plan["tasks"]}, {"BOUNDARY_UNKNOWN"})
        self.assertEqual(P.check_assignment(plan), [])

    def test_explicit_group_id_wins_over_derivation(self):
        occs = [el("A", 1, "PARAGRAPH", groupId="G-X"), el("B", 2, "PARAGRAPH", groupId="G-X")]
        plan = P.plan_tasks(inputs_for(occs))
        self.assertEqual(len(plan["tasks"]), 1)
        self.assertEqual(sorted(set(primary_ids(plan["tasks"][0]))), ["A", "B"])

    def test_exception_continues_condition_and_is_not_cut(self):
        occs = [el("C1", 1, "PARAGRAPH", 2000), el("E1", 2, "PARAGRAPH", 1500, continuesFrom="C1"),
                el("E2", 3, "PARAGRAPH", 100, continuesFrom="E1"), el("Q", 4, "PARAGRAPH", 100)]
        inputs = inputs_for(occs, policy=dict(outputTokensPerObligation=1500))
        inputs["model"] = dict(contextLimit=40000, outputLimit=4500)
        plan = P.plan_tasks(inputs)
        self.assertEqual(P.check_assignment(plan), [])
        group_tasks = [t for t in plan["tasks"] if "C1" in primary_ids(t)]
        self.assertEqual(len(group_tasks), 2)
        for t in plan["tasks"]:
            self.assertIn(set(primary_ids(t)) & {"C1", "E1", "E2"}, (set(), {"C1", "E1", "E2"}))

    def test_continuation_target_missing_or_cyclic_is_boundary_unknown(self):
        occs = [el("A", 1, "PARAGRAPH", continuesFrom="NOPE"), el("B", 2, "PARAGRAPH", continuesFrom="C"),
                el("C", 3, "PARAGRAPH", continuesFrom="B")]
        plan = P.plan_tasks(inputs_for(occs))
        self.assertEqual({t["blockReason"] for t in plan["tasks"]}, {"BOUNDARY_UNKNOWN"})
        self.assertEqual(P.check_assignment(plan), [])

    def test_inputs_not_mutated(self):
        occs = [el(f"R{i}", i, "TABLE_ROW", unitId="T1") for i in range(1, 3)] + [el("AUX-H", 90, "PARAGRAPH")]
        tables = {"T1": dict(headerOccurrenceId="AUX-H")}
        before = deepcopy(occs)
        P.plan_tasks(inputs_for(occs, tables=tables))
        self.assertEqual(occs, before)


class TableSplitTest(unittest.TestCase):
    def table_inputs(self, rows=8, row_tokens=1000, **policy):
        occs = [el(f"R{i}", i, "TABLE_ROW", row_tokens, unitId="T1") for i in range(1, rows + 1)]
        occs += [el("AUX-H", 90, "PARAGRAPH", 200), el("AUX-F1", 91, "PARAGRAPH", 100), el("AUX-F2", 92, "PARAGRAPH", 100),
                 el("AUX-T", 93, "PARAGRAPH", 50)]
        tables = {"T1": dict(headerOccurrenceId="AUX-H", footnoteOccurrenceIds=["AUX-F1", "AUX-F2"],
                             titleOccurrenceId="AUX-T")}
        return inputs_for(occs, tables=tables, policy=dict(maxPrimaryTokens=3000, **policy))

    def test_large_table_split_into_row_groups_with_header_and_footnotes(self):
        plan = P.plan_tasks(self.table_inputs())
        self.assertEqual(P.check_assignment(plan), [])
        tasks = plan["tasks"]
        self.assertGreater(len(tasks), 1)
        seen = []
        for t in tasks:
            self.assertEqual(t["status"], "PLANNED")
            self.assertEqual(t["tableId"], "T1")
            reasons = {s["occurrenceId"]: s["reason"] for s in t["supplementary"]}
            self.assertEqual(reasons, {"AUX-T": "TABLE_TITLE", "AUX-H": "TABLE_HEADER", "AUX-F1": "TABLE_FOOTNOTE",
                                       "AUX-F2": "TABLE_FOOTNOTE"})
            self.assertTrue(all(s["required"] and s["status"] == "AVAILABLE" for s in t["supplementary"]))
            self.assertTrue(set(primary_ids(t)).isdisjoint(reasons))
            rows = sorted(set(primary_ids(t)))
            for r in rows:
                self.assertNotIn(r, seen)
            seen += rows
            self.assertLessEqual(t["budget"]["primaryTokensEstimate"], 3000)
            self.assertEqual(len({e["perspectiveId"] for e in t["primary"]}), 2)
        self.assertEqual(sorted(seen), [f"R{i}" for i in range(1, 9)])

    def test_row_groups_are_contiguous(self):
        plan = P.plan_tasks(self.table_inputs())
        order = [i for t in plan["tasks"] for i in dict.fromkeys(primary_ids(t))]
        self.assertEqual(order, [f"R{i}" for i in range(1, 9)])

    def test_footnote_refs_restrict_footnotes(self):
        inputs = self.table_inputs(rows=2, row_tokens=2000)
        inputs["occurrences"][0]["footnoteRefs"] = ["AUX-F2"]
        plan = P.plan_tasks(inputs)
        task = next(t for t in plan["tasks"] if "R1" in primary_ids(t))
        notes = {s["occurrenceId"] for s in task["supplementary"] if s["reason"] == "TABLE_FOOTNOTE"}
        self.assertEqual(notes, {"AUX-F2"})
        other = next(t for t in plan["tasks"] if "R2" in primary_ids(t))
        self.assertEqual({s["occurrenceId"] for s in other["supplementary"] if s["reason"] == "TABLE_FOOTNOTE"},
                         {"AUX-F1", "AUX-F2"})

    def test_missing_footnote_blocks_instead_of_dropping(self):
        inputs = self.table_inputs(rows=2)
        inputs["occurrences"][3]["status"] = "unavailable"
        plan = P.plan_tasks(inputs)
        self.assertEqual({t["blockReason"] for t in plan["tasks"]}, {"MISSING_REQUIRED_CONTEXT"})
        self.assertEqual(P.check_assignment(plan), [])

    def test_unknown_table_or_oversize_row(self):
        inputs = self.table_inputs(rows=2)
        inputs["occurrences"][0]["unitId"] = "T-UNKNOWN"
        plan = P.plan_tasks(inputs)
        blocked = next(t for t in plan["tasks"] if "R1" in primary_ids(t))
        self.assertEqual(blocked["blockReason"], "BOUNDARY_UNKNOWN")
        inputs = self.table_inputs(rows=3)
        inputs["occurrences"][1]["tokens"] = 9000
        plan = P.plan_tasks(inputs)
        over = [t for t in plan["tasks"] if t["status"] == "BLOCKED"]
        self.assertEqual({t["blockReason"] for t in over}, {"OVERSIZE"})
        self.assertEqual({tuple(t["oversizeElementTypes"]) for t in over}, {("TABLE_ROW",)})
        self.assertEqual({i for t in over for i in primary_ids(t)}, {"R2"})
        self.assertEqual(P.check_assignment(plan), [])

    def test_resplit_keeps_table_context(self):
        inputs = self.table_inputs(rows=6, row_tokens=500)
        plan = P.plan_tasks(inputs)
        parent = max(plan["tasks"], key=lambda t: len(t["primary"]))
        children = P.resplit_task(plan, parent["taskId"], "OUTPUT_TRUNCATED", [], inputs["occurrences"])
        self.assertGreater(len(children), 1)
        for c in children:
            self.assertIn("AUX-H", [s["occurrenceId"] for s in c["supplementary"]])


class OversizeElementTest(unittest.TestCase):
    def test_formula_code_figure_oversize_is_explicit(self):
        occs = [el("F1", 1, "FORMULA", 9000), el("C1", 2, "CODE", 9000), el("G1", 3, "FIGURE", 9000),
                el("S1", 4, "FSM", 9000, unitId="FSM-1"), el("OK", 5, "PARAGRAPH", 100)]
        plan = P.plan_tasks(inputs_for(occs, perspectives=("PER-1",)))
        by_type = {tuple(t["oversizeElementTypes"])[0]: t for t in plan["tasks"] if t["status"] == "BLOCKED"}
        self.assertEqual(set(by_type), {"FORMULA", "CODE", "FIGURE", "FSM"})
        for t in by_type.values():
            self.assertEqual((t["blockReason"], t["unsplittable"]), ("OVERSIZE", True))
        self.assertEqual(sum(t["status"] == "PLANNED" for t in plan["tasks"]), 1)
        self.assertEqual(P.check_assignment(plan), [])

    def figure_inputs(self):
        occs = [el("FIG", 1, "FIGURE", 500), el("REG1", 2, "FIGURE_REGION", 1000, overviewOccurrenceId="FIG"),
                el("REG2", 3, "FIGURE_REGION", 1000, overviewOccurrenceId="FIG")]
        return inputs_for(occs, perspectives=("PER-1",), policy=dict(maxGroupsPerTask=1))

    def test_figure_regions_link_overview_and_do_not_complete_it(self):
        plan = P.plan_tasks(self.figure_inputs())
        self.assertEqual(P.check_assignment(plan), [])
        for region in ("REG1", "REG2"):
            task = next(t for t in plan["tasks"] if primary_ids(t) == [region])
            self.assertEqual([(s["occurrenceId"], s["reason"], s["required"]) for s in task["supplementary"]],
                             [("FIG", "FIGURE_OVERVIEW", True)])
        plan["tasks"] = [t for t in plan["tasks"] if primary_ids(t) != ["FIG"]]
        self.assertIn(("FIG", "UNASSIGNED"), [(f["occurrenceId"], f["code"]) for f in P.check_assignment(plan)])

    def test_region_blocked_when_overview_unavailable(self):
        inputs = self.figure_inputs()
        inputs["occurrences"][0]["status"] = "unavailable"
        plan = P.plan_tasks(inputs)
        for region in ("REG1", "REG2"):
            task = next(t for t in plan["tasks"] if primary_ids(t) == [region])
            self.assertEqual((task["status"], task["missingContext"]), ("BLOCKED", ["FIG"]))
        self.assertEqual(P.check_assignment(plan), [])


if __name__ == "__main__":
    unittest.main()
