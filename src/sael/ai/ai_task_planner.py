"""Deterministic AI task planner for SEC-009 (candidate contract, no AI/API calls)."""
from hashlib import sha256
from collections import Counter
from copy import deepcopy
import json
import os

PLANNER_VERSION = "candidate-1"
RESULT_CONTRACT_VERSION = "candidate-1"
DEFAULT_PASS = {"passId": "primary", "role": "primary"}


def pass_predicate(pass_info):
    perspectives, occurrences = set(pass_info.get("perspectiveIds") or ()), set(pass_info.get("occurrenceIds") or ())
    return lambda o: (not perspectives or o["perspectiveId"] in perspectives) and \
        (not occurrences or o["occurrenceId"] in occurrences)
DEFAULT_POLICY = dict(
    maxPrimaryTokens=4000, maxGroupsPerTask=3, instructionBaseTokens=500,
    instructionPerPerspectiveTokens=100, outputTokensPerObligation=250,
    safetyTokens=500, maxContextDepth=2, maxSplitDepth=4)
CONSERVATIVE_MODEL = dict(contextLimit=8000, outputLimit=2000)
RESPLIT_REASONS = frozenset({"BUDGET_EXCEEDED", "OUTPUT_TRUNCATED", "PARTIAL_RESULT"})


class PlanConflict(Exception):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value):
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def _rev_key(obligation):
    return obligation.get("revisionKey", "perspectiveRevision")


def obligation_key(obligation):
    return (obligation["occurrenceId"], obligation["perspectiveId"])


def _primary_entry(obligation):
    return {"occurrenceId": obligation["occurrenceId"], "perspectiveId": obligation["perspectiveId"],
            _rev_key(obligation): obligation["revision"]}


def _entry_revision(entry):
    return entry.get("perspectiveRevision", entry.get("packRevision"))


def _positive(value):
    return type(value) is int and value > 0


def _resolve_model(model, diagnostics):
    model = model or {}
    if _positive(model.get("contextLimit")) and _positive(model.get("outputLimit")):
        return {k: model[k] for k in ("contextLimit", "outputLimit")}
    diagnostics.append({"code": "MODEL_CAPABILITY_UNKNOWN", "detail": "conservative limits applied"})
    return dict(CONSERVATIVE_MODEL)


class _Context:
    """Supplementary closure and budget estimation for one planning input."""

    def __init__(self, occurrences, policy, model):
        self.occ, self.policy, self.model = occurrences, policy, model
        self._closure = {}

    def closure(self, occurrence_id):
        cached = self._closure.get(occurrence_id)
        if cached is None:
            cached = self._closure[occurrence_id] = self._walk(occurrence_id)
        return cached

    def _walk(self, root):
        items, diagnostics = {}, []
        depth_limit = self.policy["maxContextDepth"]
        frontier, seen = [(root, True, (root,))], {root: True}
        for depth in range(1, depth_limit + 1):
            nxt = []
            for source, chain_required, path in frontier:
                for ref in (self.occ.get(source) or {}).get("requires", ()):
                    target = ref["occurrenceId"]
                    required = chain_required and bool(ref.get("required", False))
                    if target in path:
                        diagnostics.append({"code": "CONTEXT_CYCLE", "occurrenceId": root, "via": target})
                        continue
                    prior = items.get(target)
                    if prior is None:
                        items[target] = dict(occurrenceId=target, reason=ref["reason"], required=required,
                                             priority=ref.get("priority", 100))
                    else:
                        prior["required"] = prior["required"] or required
                        prior["priority"] = min(prior["priority"], ref.get("priority", 100))
                    # A later required path must propagate through a node first
                    # reached through optional context, including its descendants.
                    if target not in seen or (required and not seen[target]):
                        seen[target] = required
                        nxt.append((target, required, path + (target,)))
            frontier = nxt
        if frontier and any((self.occ.get(s) or {}).get("requires") for s, _, _ in frontier):
            diagnostics.append({"code": "CONTEXT_DEPTH_LIMIT", "occurrenceId": root, "depth": depth_limit})
            for source, chain_required, _ in frontier:
                if chain_required:
                    for ref in (self.occ.get(source) or {}).get("requires", ()):
                        if ref.get("required", False):
                            diagnostics.append({"code": "REQUIRED_CONTEXT_DEPTH_LIMIT",
                                                "occurrenceId": ref["occurrenceId"]})
        return items, diagnostics

    def _tokens(self, occurrence_id):
        return self.occ[occurrence_id]["tokens"]

    def estimate(self, obligations):
        """Return (budget, supplementary, missing, diagnostics, fits)."""
        primary_ids = sorted({o["occurrenceId"] for o in obligations}, key=lambda i: (self.occ[i]["order"], i))
        primary_set = set(primary_ids)
        merged, diagnostics = {}, []
        for occurrence_id in primary_ids:
            items, diag = self.closure(occurrence_id)
            diagnostics.extend(diag)
            for target, item in items.items():
                if target in primary_set:
                    continue
                prior = merged.get(target)
                if prior is None:
                    merged[target] = dict(item)
                else:
                    prior["required"] = prior["required"] or item["required"]
                    prior["priority"] = min(prior["priority"], item["priority"])
        supplementary = []
        missing = []
        for d in diagnostics:
            if d["code"] != "REQUIRED_CONTEXT_DEPTH_LIMIT":
                continue
            target = d["occurrenceId"]
            if target in merged:
                merged[target]["required"] = True
            elif target not in primary_set:
                missing.append({"occurrenceId": target, "reason": "CONTEXT_DEPTH_LIMIT"})
        for target in sorted(merged, key=lambda t: (merged[t]["priority"], t)):
            item, source = merged[target], self.occ.get(target)
            available = source is not None and source.get("status", "available") == "available"
            entry = dict(item, status="AVAILABLE" if available else "UNAVAILABLE",
                         version=(source or {}).get("version"), digest=(source or {}).get("digest"))
            if not available:
                (missing if item["required"] else diagnostics).append(
                    entry if item["required"] else {"code": "OPTIONAL_CONTEXT_UNAVAILABLE", "occurrenceId": target})
            supplementary.append(entry)
        perspectives = {o["perspectiveId"] for o in obligations}
        policy = self.policy
        primary_tokens = sum(self._tokens(i) for i in primary_ids)
        instruction = policy["instructionBaseTokens"] + policy["instructionPerPerspectiveTokens"] * len(perspectives)
        output = policy["outputTokensPerObligation"] * len(obligations)
        fixed = primary_tokens + instruction + output + policy["safetyTokens"]
        limit = self.model["contextLimit"]
        supp_tokens, kept = 0, []
        for entry in supplementary:
            if entry["status"] != "AVAILABLE":
                kept.append(entry)
                continue
            cost = self._tokens(entry["occurrenceId"])
            if entry["required"] or fixed + supp_tokens + cost <= limit:
                supp_tokens += cost
                kept.append(entry)
            else:
                diagnostics.append({"code": "OPTIONAL_CONTEXT_OMITTED", "occurrenceId": entry["occurrenceId"],
                                    "reason": "BUDGET"})
        budget = dict(primaryTokensEstimate=primary_tokens, supplementaryTokensEstimate=supp_tokens,
                      instructionTokensEstimate=instruction, outputTokensReserve=output,
                      safetyTokensReserve=policy["safetyTokens"])
        fits = (fixed + supp_tokens <= limit and output <= self.model["outputLimit"]
                and primary_tokens <= policy["maxPrimaryTokens"])
        return budget, kept, missing, diagnostics, fits


def _normalise_policy(policy):
    merged = dict(DEFAULT_POLICY)
    merged.update(policy or {})
    for key in DEFAULT_POLICY:
        if not _positive(merged[key]):
            raise ValueError(f"invalid policy: {key}")
    return merged


def _validate_inputs(occurrences, obligations):
    seen = set()
    for o in obligations:
        key = obligation_key(o)
        if key in seen:
            raise ValueError(f"duplicate expected obligation: {key}")
        seen.add(key)
        if o["occurrenceId"] not in occurrences:
            raise ValueError(f"obligation references unknown occurrence: {o['occurrenceId']}")


ATOMIC_TYPES = frozenset({"PARAGRAPH", "LIST_ITEM", "FIGURE", "FIGURE_REGION", "FSM", "FORMULA", "CODE", "EXTERNAL_REF"})
ELEMENT_TYPES = ATOMIC_TYPES | {"TABLE_ROW"}
UNIT_REQUIRED = frozenset({"LIST_ITEM", "TABLE_ROW", "FSM"})
GROUP_PREFIX = {"LIST_ITEM": "LIST", "TABLE_ROW": "TABLE"}


def resolve_boundaries(occurrences, tables=None):
    """Derive groupId and table/figure context links from element types; input dicts are not mutated.

    An explicit groupId wins. Otherwise the unit is (elementType, unitId); unitId defaults to the
    occurrence itself except for LIST_ITEM/TABLE_ROW/FSM, which need it (else BOUNDARY_UNKNOWN).
    continuesFrom attaches a condition/exception occurrence to the group of the occurrence it continues."""
    tables = tables or {}
    by_id = {o["occurrenceId"]: o for o in occurrences}
    if len(by_id) != len(occurrences):
        raise ValueError("duplicate occurrenceId in boundary input")
    resolved = {}

    def base_group(o):
        if o.get("groupId"):
            return o["groupId"]
        etype = o.get("elementType")
        if etype not in ELEMENT_TYPES:
            return None
        unit = o.get("unitId")
        if unit is None:
            if etype in UNIT_REQUIRED:
                return None
            unit = o["occurrenceId"]
        if etype == "TABLE_ROW" and unit not in tables:
            return None
        return f"{GROUP_PREFIX.get(etype, etype)}:{unit}"

    def group_of(o):
        # Resolve each continuation chain once without recursion. Long document
        # lists and malformed cycles must remain bounded.
        trail, visited = [], set()
        while o is not None:
            oid = o["occurrenceId"]
            if oid in resolved:
                gid = resolved[oid]
                break
            if oid in visited:
                gid = None
                break
            visited.add(oid)
            trail.append(oid)
            parent_id = o.get("continuesFrom")
            if o.get("groupId") or parent_id is None:
                gid = base_group(o)
                break
            o = by_id.get(parent_id)
        else:
            gid = None
        for oid in trail:
            resolved[oid] = gid
        return gid

    out = []
    for o in occurrences:
        copy = dict(o, groupId=group_of(o))
        requires = list(o.get("requires", ()))
        etype = o.get("elementType")
        table = tables.get(o.get("unitId")) if etype == "TABLE_ROW" else None
        if table:
            for key, reason, priority in (("titleOccurrenceId", "TABLE_TITLE", 5), ("headerOccurrenceId", "TABLE_HEADER", 10)):
                if table.get(key):
                    requires.append(dict(occurrenceId=table[key], reason=reason, required=True, priority=priority))
            refs = o.get("footnoteRefs")
            for note in table.get("footnoteOccurrenceIds", ()):
                if refs is None or note in refs:
                    requires.append(dict(occurrenceId=note, reason="TABLE_FOOTNOTE", required=True, priority=20))
        if etype == "FIGURE_REGION" and o.get("overviewOccurrenceId"):
            requires.append(dict(occurrenceId=o["overviewOccurrenceId"], reason="FIGURE_OVERVIEW", required=True, priority=1))
        if requires:
            seen, merged = set(), []
            for ref in requires:
                if (ref["occurrenceId"], ref["reason"]) not in seen:
                    seen.add((ref["occurrenceId"], ref["reason"]))
                    merged.append(ref)
            copy["requires"] = merged
        out.append(copy)
    return out


def _block_reason(occurrence, context):
    if occurrence.get("status", "available") != "available":
        return occurrence.get("blockedReason") or "SOURCE_UNAVAILABLE"
    if not occurrence.get("groupId"):
        return "BOUNDARY_UNKNOWN"
    return None


class _Builder:
    def __init__(self, plan_id, scope_id, scope_digest, pass_info):
        self.plan_id, self.scope_id, self.scope_digest, self.pass_info = plan_id, scope_id, scope_digest, pass_info
        self.tasks = []

    def add(self, obligations, context, status="PLANNED", reason=None, parent=None, depth=0, extra=None):
        budget, supplementary, missing, diagnostics, _ = context.estimate(obligations)
        task = {
            "taskId": f"TASK-{len(self.tasks) + 1:06d}", "planId": self.plan_id, "scopeId": self.scope_id,
            "plannerVersion": PLANNER_VERSION, "passId": self.pass_info["passId"], "role": self.pass_info["role"],
            "primary": [_primary_entry(o) for o in obligations], "supplementary": supplementary,
            "budget": budget, "dependencies": [], "status": status, "resultContractVersion": RESULT_CONTRACT_VERSION,
            "splitDepth": depth, "parentTaskId": parent, "diagnostics": diagnostics}
        if status == "PLANNED" and missing:
            task["status"], reason = "BLOCKED", "MISSING_REQUIRED_CONTEXT"
        if missing:
            task["missingContext"] = [m["occurrenceId"] for m in missing]
        if task["status"] == "BLOCKED":
            task["blockReason"] = reason
        task.update(extra or {})
        task["inputDigest"] = digest([self.scope_digest, task["passId"], task["primary"], task["supplementary"],
                                      PLANNER_VERSION, RESULT_CONTRACT_VERSION])
        self.tasks.append(task)
        return task


def _sorted(context, obligations):
    occ = context.occ
    return sorted(obligations, key=lambda o: (occ[o["occurrenceId"]]["order"], o["occurrenceId"], o["perspectiveId"]))


def _oversize_extra(context, obligations):
    types = sorted({context.occ[o["occurrenceId"]].get("elementType") or "UNKNOWN" for o in obligations})
    return {"unsplittable": True, "oversizeElementTypes": types}


def _pack_group(builder, context, group, parent=None, depth=0, extra=None):
    """Split one indivisible source group by perspective only; every task keeps the whole source group.

    A perspective whose whole source group still exceeds the budget stays BLOCKED/OVERSIZE."""
    columns = {}
    for obligation in group:
        columns.setdefault(obligation["perspectiveId"], []).append(obligation)
    chunk = []
    for perspective in sorted(columns):
        unit = columns[perspective]
        if not context.estimate(unit)[4]:
            if chunk:
                builder.add(_sorted(context, chunk), context, parent=parent, depth=depth, extra=extra)
                chunk = []
            builder.add(_sorted(context, unit), context, "BLOCKED", "OVERSIZE", parent, depth,
                        dict(extra or {}, **_oversize_extra(context, unit)))
        elif chunk and not context.estimate(chunk + unit)[4]:
            builder.add(_sorted(context, chunk), context, parent=parent, depth=depth, extra=extra)
            chunk = list(unit)
        else:
            chunk = chunk + unit
    if chunk:
        builder.add(_sorted(context, chunk), context, parent=parent, depth=depth, extra=extra)


def _is_table(context, group):
    return all(context.occ[o["occurrenceId"]].get("elementType") == "TABLE_ROW" for o in group)


def _split_table_rows(builder, context, group, parent=None, depth=0):
    """Split an oversize table at row boundaries; header/title/footnotes come back as supplementary per task."""
    rows = {}
    for obligation in _sorted(context, group):
        rows.setdefault(obligation["occurrenceId"], []).append(obligation)
    extra = {"tableId": context.occ[next(iter(rows))].get("unitId")}
    chunk = []
    for row in rows.values():
        if not context.estimate(row)[4]:
            if chunk:
                builder.add(chunk, context, parent=parent, depth=depth, extra=extra)
                chunk = []
            _pack_group(builder, context, row, parent, depth, extra)
        elif chunk and not context.estimate(chunk + row)[4]:
            builder.add(chunk, context, parent=parent, depth=depth, extra=extra)
            chunk = list(row)
        else:
            chunk = chunk + row
    if chunk:
        builder.add(chunk, context, parent=parent, depth=depth, extra=extra)


def _plan_obligations(builder, context, obligations, parent=None, depth=0):
    occ = context.occ
    groups = {}
    for o in sorted(obligations, key=lambda o: (occ[o["occurrenceId"]]["order"], o["occurrenceId"], o["perspectiveId"])):
        gid = occ[o["occurrenceId"]].get("groupId") or f"UNGROUPED:{o['occurrenceId']}"
        groups.setdefault(gid, []).append(o)
    current, current_groups = [], 0
    for group in groups.values():
        reasons = {_block_reason(occ[o["occurrenceId"]], context) for o in group} - {None}
        if reasons:
            builder.add(group, context, "BLOCKED", sorted(reasons)[0], parent, depth)
            continue
        if context.estimate(group)[2]:
            builder.add(group, context, "BLOCKED", "MISSING_REQUIRED_CONTEXT", parent, depth)
            continue
        trial = current + group
        if current and current_groups < context.policy["maxGroupsPerTask"] and context.estimate(trial)[4]:
            current, current_groups = trial, current_groups + 1
            continue
        if current:
            builder.add(current, context, parent=parent, depth=depth)
            current, current_groups = [], 0
        if context.estimate(group)[4]:
            current, current_groups = list(group), 1
        elif _is_table(context, group):
            _split_table_rows(builder, context, group, parent, depth)
        else:
            _pack_group(builder, context, group, parent, depth)
    if current:
        builder.add(current, context, parent=parent, depth=depth)


def _find_cycles(tasks):
    index, low, on_stack, stack, counter, cycles = {}, {}, set(), [], [0], []
    edges = {t["taskId"]: t["dependencies"] for t in tasks}
    for start in edges:
        if start in index:
            continue
        work = [(start, iter(edges[start]))]
        index[start] = low[start] = counter[0]
        counter[0] += 1
        stack.append(start)
        on_stack.add(start)
        while work:
            node, it = work[-1]
            advanced = False
            for nxt in it:
                if nxt not in edges:
                    continue
                if nxt not in index:
                    index[nxt] = low[nxt] = counter[0]
                    counter[0] += 1
                    stack.append(nxt)
                    on_stack.add(nxt)
                    work.append((nxt, iter(edges[nxt])))
                    advanced = True
                    break
                if nxt in on_stack:
                    low[node] = min(low[node], index[nxt])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                component = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                if len(component) > 1 or node in edges[node]:
                    cycles.append(sorted(component))
    return cycles


def _link_dependencies(tasks, occurrences):
    owners = {}
    for task in tasks:
        if task["status"] == "SUPERSEDED":
            continue
        for entry in task["primary"]:
            owners.setdefault((task["passId"], entry["occurrenceId"]), set()).add(task["taskId"])
    for task in tasks:
        deps = set()
        for entry in task["primary"]:
            for dep in occurrences[entry["occurrenceId"]].get("dependsOn", ()):
                deps |= owners.get((task["passId"], dep), set())
        deps.discard(task["taskId"])
        task["dependencies"] = sorted(deps)
    by_id = {t["taskId"]: t for t in tasks}
    diagnostics = []
    for component in _find_cycles([t for t in tasks if t["status"] != "SUPERSEDED"]):
        diagnostics.append({"code": "DEPENDENCY_CYCLE", "taskIds": component,
                            "resolution": "JOINT_ANALYSIS_OR_HUMAN_REVIEW"})
        for task_id in component:
            task = by_id[task_id]
            if task["status"] == "PLANNED":
                task["status"], task["blockReason"] = "BLOCKED", "DEPENDENCY_CYCLE"
    return diagnostics


def _summary(tasks):
    live = [t for t in tasks if t["status"] != "SUPERSEDED"]
    blocked = [t for t in live if t["status"] == "BLOCKED"]
    return {"taskCount": len(live), "blockedCount": len(blocked),
            "obligationCount": sum(len(t["primary"]) for t in live),
            "primaryTokensEstimate": sum(t["budget"]["primaryTokensEstimate"] for t in live),
            "supplementaryTokensEstimate": sum(t["budget"]["supplementaryTokensEstimate"] for t in live),
            "outputTokensReserve": sum(t["budget"]["outputTokensReserve"] for t in live)}


def plan_tasks(inputs):
    """Build a plan; identical inputs yield identical tasks and planDigest."""
    diagnostics = []
    policy = _normalise_policy(inputs.get("policy"))
    model = _resolve_model(inputs.get("model"), diagnostics)
    occurrences = {o["occurrenceId"]: o for o in resolve_boundaries(inputs["occurrences"], inputs.get("tables"))}
    if len(occurrences) != len(inputs["occurrences"]):
        raise ValueError("duplicate occurrenceId")
    expected = inputs["obligations"]
    _validate_inputs(occurrences, expected)
    passes = inputs.get("passes") or [DEFAULT_PASS]
    if len({p["passId"] for p in passes}) != len(passes):
        raise ValueError("duplicate passId")
    scope_digest = digest(dict(inputs, policy=policy))
    plan_id = f"PLAN-{scope_digest[:12]}"
    to_plan = [o for o in expected if o.get("state", "pending") != "valid"]
    context = _Context(occurrences, policy, model)
    tasks = []
    for pass_info in passes:
        builder = _Builder(plan_id, inputs["scopeId"], scope_digest, pass_info)
        builder.tasks = tasks
        matches = pass_predicate(pass_info)
        _plan_obligations(builder, context, [o for o in to_plan if matches(o)])
    diagnostics.extend(_link_dependencies(tasks, occurrences))
    plan = {"planId": plan_id, "scopeId": inputs["scopeId"], "projectId": inputs.get("projectId"),
            "snapshotId": inputs.get("snapshotId"), "profileId": inputs.get("profileId"),
            "plannerVersion": PLANNER_VERSION, "scopeDigest": scope_digest, "policy": policy, "model": model,
            "passes": passes, "status": "PLANNED", "tasks": tasks, "diagnostics": diagnostics,
            "tables": inputs.get("tables") or {},
            "expected": [dict(o, state=o.get("state", "pending")) for o in expected]}
    plan["summary"] = _summary(tasks)
    plan["planDigest"] = digest({k: plan[k] for k in plan if k != "planDigest"})
    return plan


def check_assignment(plan, expected=None):
    """Compare expected obligations with task assignments; PRIMARY only, SUPPLEMENTARY never counts."""
    expected = plan["expected"] if expected is None else expected
    by_key = {obligation_key(o): o for o in expected}
    to_plan = {k for k, o in by_key.items() if o.get("state", "pending") != "valid"}
    pass_ids = {p["passId"] for p in plan["passes"]}
    findings, assigned = [], {}
    for key, count in Counter(obligation_key(o) for o in expected).items():
        if count > 1:
            findings.append(dict(code="DUPLICATE_EXPECTED", occurrenceId=key[0], perspectiveId=key[1]))
    for field, values in (("PASS", [p["passId"] for p in plan["passes"]]),
                          ("TASK", [t["taskId"] for t in plan["tasks"]])):
        for identifier, count in Counter(values).items():
            if count > 1:
                findings.append(dict(code="DUPLICATE_" + field + "_ID", id=identifier))
    pass_matches = {p["passId"]: pass_predicate(p) for p in plan["passes"]}
    for task in plan["tasks"]:
        if task["status"] == "SUPERSEDED":
            continue
        if task["passId"] not in pass_ids:
            findings.append({"code": "UNKNOWN_PASS", "taskId": task["taskId"], "passId": task["passId"]})
        for entry in task["primary"]:
            key = (entry["occurrenceId"], entry["perspectiveId"])
            expected_entry = by_key.get(key)
            where = {"taskId": task["taskId"], "occurrenceId": key[0], "perspectiveId": key[1]}
            if expected_entry is None:
                findings.append(dict(where, code="UNKNOWN_ID"))
                continue
            if _entry_revision(entry) != expected_entry["revision"]:
                findings.append(dict(where, code="VERSION_MISMATCH", expected=expected_entry["revision"],
                                     actual=_entry_revision(entry)))
                continue
            if key not in to_plan:
                findings.append(dict(where, code="OUT_OF_SCOPE"))
                continue
            assigned.setdefault((key, task["passId"]), []).append(task["taskId"])
    for key in sorted(to_plan):
        for pass_id in sorted(pass_ids):
            if not pass_matches[pass_id](by_key[key]):
                if assigned.get((key, pass_id)):
                    findings.append(dict(occurrenceId=key[0], perspectiveId=key[1], passId=pass_id, code="PASS_OUT_OF_SCOPE"))
                continue
            owners = assigned.get((key, pass_id), [])
            where = {"occurrenceId": key[0], "perspectiveId": key[1], "passId": pass_id}
            if not owners:
                findings.append(dict(where, code="UNASSIGNED"))
            elif len(owners) > 1:
                findings.append(dict(where, code="DUPLICATE", taskIds=owners))
    ids = {t["taskId"] for t in plan["tasks"]}
    for task in plan["tasks"]:
        for dep in task["dependencies"]:
            if dep not in ids:
                findings.append({"code": "UNKNOWN_DEPENDENCY", "taskId": task["taskId"], "dependsOn": dep})
    for component in _find_cycles([t for t in plan["tasks"] if t["status"] != "SUPERSEDED"]):
        findings.append({"code": "DEPENDENCY_CYCLE", "taskIds": component})
    return findings


def resplit_task(plan, task_id, reason, completed=(), occurrences=None):
    """Publish a resplit only after all children and dependencies have been checked."""
    staged = dict(plan, tasks=deepcopy(plan["tasks"]), diagnostics=deepcopy(plan["diagnostics"]))
    children = _resplit_task(staged, task_id, reason, completed, occurrences)
    # Preserve existing task objects held by callers while publishing the staged result.
    old_tasks = plan["tasks"]
    for original, updated in zip(old_tasks, staged["tasks"]):
        original.clear()
        original.update(updated)
    old_tasks.extend(staged["tasks"][len(old_tasks):])
    plan.update(staged)
    plan["tasks"] = old_tasks
    return children


def _resplit_task(plan, task_id, reason, completed, occurrences):
    """Supersede one task and plan its remaining obligations with a tightened budget."""
    if reason not in RESPLIT_REASONS:
        raise ValueError(f"unsupported resplit reason: {reason}")
    if plan["status"] == "STALE":
        raise ValueError("plan is stale")
    parent = next((t for t in plan["tasks"] if t["taskId"] == task_id), None)
    if parent is None or parent["status"] in {"SUPERSEDED", "STALE"}:
        raise ValueError("task cannot be resplit")
    done = {tuple(k) for k in completed}
    expected = {obligation_key(o): o for o in plan["expected"]}
    remaining = [expected[(e["occurrenceId"], e["perspectiveId"])] for e in parent["primary"]
                 if (e["occurrenceId"], e["perspectiveId"]) not in done]
    if not all((e["occurrenceId"], e["perspectiveId"]) in expected for e in parent["primary"]):
        raise ValueError("task references unknown obligation")
    if occurrences is None:
        raise ValueError("occurrences are required")
    occ = resolve_boundaries(occurrences, plan.get("tables"))
    policy = dict(plan["policy"])
    depth = parent["splitDepth"] + 1
    pass_info = next(p for p in plan["passes"] if p["passId"] == parent["passId"])
    parent["status"] = "SUPERSEDED"
    parent["supersededReason"] = reason
    start = len(plan["tasks"])
    builder = _Builder(plan["planId"], plan["scopeId"], plan["scopeDigest"], pass_info)
    builder.tasks = plan["tasks"]
    if depth > policy["maxSplitDepth"] or len(remaining) <= 1 and reason != "PARTIAL_RESULT":
        for o in remaining:
            builder.add([o], _Context({o_["occurrenceId"]: o_ for o_ in occ}, policy, plan["model"]),
                        "BLOCKED", "SPLIT_LIMIT" if depth > policy["maxSplitDepth"] else "MIN_UNIT", parent["taskId"], depth)
    else:
        context_occ = {o_["occurrenceId"]: o_ for o_ in occ}
        if reason != "PARTIAL_RESULT":
            policy["maxPrimaryTokens"] = max(1, parent["budget"]["primaryTokensEstimate"] // 2)
            policy["maxGroupsPerTask"] = 1
            half = max(1, len(remaining) // 2)
            model = dict(plan["model"], outputLimit=min(plan["model"]["outputLimit"],
                         policy["outputTokensPerObligation"] * half))
        else:
            model = plan["model"]
        _plan_obligations(builder, _Context(context_occ, policy, model), remaining, parent["taskId"], depth)
    children = plan["tasks"][start:]
    parent["childTaskIds"] = [c["taskId"] for c in children]
    child_keys = sorted(k for c in children for k in ((e["occurrenceId"], e["perspectiveId"]) for e in c["primary"]))
    if child_keys != sorted((o["occurrenceId"], o["perspectiveId"]) for o in remaining):
        raise ValueError("child obligations differ from parent remaining set")
    plan["diagnostics"].extend(_link_dependencies(plan["tasks"], {o_["occurrenceId"]: o_ for o_ in occ}))
    plan["summary"] = _summary(plan["tasks"])
    plan["planDigest"] = digest({k: plan[k] for k in plan if k != "planDigest"})
    return children


def mark_stale(plan, current_scope_digest):
    """Source changed: mark the old plan STALE so it must be replanned against the new scope."""
    if plan["scopeDigest"] == current_scope_digest:
        return False
    plan["status"] = "STALE"
    for task in plan["tasks"]:
        if task["status"] != "SUPERSEDED":
            task["status"] = "STALE"
    plan["planDigest"] = digest({k: plan[k] for k in plan if k != "planDigest"})
    return True


def save_plan(path, plan, current_scope_digest, replaces=None):
    """Atomically persist; refuses stale scopes, failed checks and concurrent writers."""
    if plan["scopeDigest"] != current_scope_digest:
        raise PlanConflict("scope digest changed since planning")
    if plan["status"] == "STALE" or check_assignment(plan):
        raise PlanConflict("plan failed assignment check")
    lock = path + ".lock"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise PlanConflict("another planner holds the lock") from None
    try:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                existing = json.load(f)
            if replaces != existing.get("planDigest"):
                raise PlanConflict("existing plan was not the replaced plan")
        elif replaces is not None:
            raise PlanConflict("replaced plan does not exist")
        temp = path + ".tmp"
        with open(temp, "w", encoding="utf-8") as f:
            f.write(canonical(plan))
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        os.close(fd)
        os.unlink(lock)


def load_plan(path):
    with open(path, encoding="utf-8") as f:
        plan = json.load(f)
    if plan["planDigest"] != digest({k: plan[k] for k in plan if k != "planDigest"}):
        raise ValueError("plan digest mismatch")
    return plan
