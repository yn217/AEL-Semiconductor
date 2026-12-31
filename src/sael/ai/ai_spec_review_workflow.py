"""Local, resumable independent specification review. No provider is invoked by default."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import uuid

from . import ai_spec_review as review


def text_digest(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def source_context(model, artifacts):
    """Read bounded, version-pinned source units from registered specification artifacts."""
    from sael.source import source_inventory
    from sael.source.model_loader import profiles
    result = {}
    for aid in dict.fromkeys(artifacts):
        record = model.records.get(aid, {})
        source = model.sources.get(aid)
        if (not source or record.get("artifactKind") != "spec" or aid in model.stale
                or model.profile not in profiles(record)):
            raise review.ReviewError("specification artifact unavailable: " + str(aid))
        for unit in source_inventory.units(aid, source_inventory.IndexedLines(source)):
            text = None
            if not unit.get("opaque") and not unit.get("diagnostics") and unit["endLine"] - unit["startLine"] < 192:
                try:
                    lines = source.read(unit["startLine"], unit["endLine"] - unit["startLine"] + 1)
                    if lines:
                        # Inventory headings hash the title without Markdown markers.
                        if unit["kind"] == "heading":
                            heading = source_inventory.HEADING.match(lines[0])
                            if heading:
                                unit = dict(unit, startColumn=heading.start(2) + 1, endColumn=heading.end(2) + 1)
                        lines[-1] = lines[-1][:unit["endColumn"] - 1]
                        lines[0] = lines[0][unit["startColumn"] - 1:]
                        candidate = "\n".join(lines)
                        if len(candidate.encode("utf8")) <= 65536 and text_digest(candidate) == unit["contentDigest"]:
                            text = candidate
                except ValueError:
                    pass
            result[unit["id"]] = dict(unit, text=text, artifactHash=source.hash,
                                      snapshotId=model.snapshot_id, profileId=model.profile)
    return result


def _input(plan, key, units, materials, rules):
    rule = next((r for r in rules if r["id"] == key["ruleId"]), None)
    if not rule:
        raise review.ReviewError("unknown review rule")
    return dict(snapshotId=plan["snapshotId"], profileId=plan["profileId"],
                targetKey=key["keyId"], rule=rule, allowedMaterials=dict(sorted(materials.items())),
                sourceUnits=[dict(id=u, text=units[u].get("text"), digest=units[u].get("contentDigest"),
                                  artifactRef=units[u].get("artifactRef")) for u in plan["sourceUnitRefs"]])


def _input_digests(plan, keys, units, materials, rules):
    """Hash the unchanged input prefix once per rule, preserving canonical payload bytes."""
    prefixes, digests = {}, {}
    for key in keys:
        rule, target = key["ruleId"], key["keyId"]
        if rule not in prefixes:
            payload = _input(plan, key, units, materials, rules)
            payload.pop("targetKey")
            # targetKey is the last top-level key in canonical order. Fall back
            # to whole payloads if the input format acquires later-sorting keys.
            if max(payload) >= "targetKey":
                return {k["keyId"]: review.digest(_input(plan, k, units, materials, rules)) for k in keys}
            digest = hashlib.sha256(review.canonical(payload)[:-1])
            digest.update(b',"targetKey":')
            prefixes[rule] = digest
        digest = prefixes[rule].copy()
        digest.update(review.canonical(target))
        digest.update(b"}")
        digests[target] = digest.hexdigest()
    return digests


def _validate_units(plan, units):
    if set(units) != set(plan["sourceUnitRefs"]):
        raise review.ReviewError("source inventory differs from plan")
    for uid, unit in units.items():
        if (unit.get("id") != uid or unit.get("snapshotId") != plan["snapshotId"]
                or unit.get("profileId") != plan["profileId"]):
            raise review.ReviewError("source inventory version mismatch")
        if unit.get("text") is not None and (not isinstance(unit["text"], str)
                or text_digest(unit["text"]) != unit.get("contentDigest")):
            raise review.ReviewError("source unit digest mismatch: " + uid)


def _check_findings(findings, key, units, plan, rules):
    if not isinstance(findings, list) or not findings:
        raise review.ReviewError("reviewer must return an explicit finding or search result")
    checked = []
    allowed = set(plan["sourceUnitRefs"] + plan["requirementRefs"] + plan["caseRefs"])
    for raw in findings:
        if not isinstance(raw, dict) or raw.get("targetKey") != key["keyId"] or raw.get("ruleId") != key["ruleId"]:
            raise review.ReviewError("finding belongs to another target")
        anchors = raw.get("sourceAnchorRefs")
        if not isinstance(anchors, list) or any(not isinstance(a, str) or a not in units
                or units[a].get("text") is None for a in anchors):
            raise review.ReviewError("finding references unavailable source evidence")
        if set(raw.get("affectedRefs", ())) - allowed:
            raise review.ReviewError("finding references a target outside the plan")
        scope = raw.get("searchScope")
        refs = scope.get("units", scope.get("sourceUnitRefs")) if isinstance(scope, dict) else scope
        if refs is not None and (not isinstance(refs, list) or any(not isinstance(u, str) or u not in units for u in refs)):
            raise review.ReviewError("finding search scope outside the plan")
        missing = [u for u in plan["sourceUnitRefs"] if units[u].get("text") is None]
        # A model cannot claim a complete search over an unrecorded scope.
        if refs is None:
            missing.append("unrecorded-search-scope")
        else:
            missing.extend(u for u in plan["sourceUnitRefs"] if u not in refs)
        item = dict(raw, missingUnits=list(dict.fromkeys([*raw.get("missingUnits", []), *missing])))
        checked.append(review.normalize_reviewer_finding(item, rules))
    return checked


class ReviewWorkflow:
    """SQLite queue with independent role attempts and immutable input bindings."""
    def __init__(self, path, *, read_only=False):
        self.path = path
        self.read_only = read_only
        if read_only:
            return
        with closing(self._db()) as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY, binding TEXT NOT NULL);
              CREATE TABLE IF NOT EXISTS jobs(plan TEXT, target TEXT, role TEXT, state TEXT NOT NULL,
                attempt INTEGER NOT NULL DEFAULT 0, token TEXT, lease REAL, output TEXT,
                PRIMARY KEY(plan,target,role));
              CREATE TABLE IF NOT EXISTS attempts(plan TEXT,target TEXT,role TEXT,attempt INTEGER,
                metadata TEXT NOT NULL, PRIMARY KEY(plan,target,role,attempt));
            """)

    def _db(self):
        location = Path(self.path).resolve().as_uri() + "?mode=ro" if self.read_only else self.path
        db = sqlite3.connect(location, timeout=15, uri=self.read_only)
        db.row_factory = sqlite3.Row
        return db

    def bind(self, plan, keys, units, materials, versions, rules=review.RULES):
        errors = review.validate_plan(plan, rules)
        if errors:
            raise review.ReviewError("; ".join(errors))
        keys = list(keys)
        _validate_units(plan, units)
        if (not isinstance(materials, dict) or any(
                not isinstance(k, str) or not k or not isinstance(v, dict)
                or set(v) != {"text", "digest"} or not isinstance(v["text"], str)
                or len(v["text"].encode("utf8")) > 65536 or text_digest(v["text"]) != v["digest"]
                for k, v in materials.items())
                or not keys or len({k["keyId"] for k in keys}) != len(keys)):
            raise review.ReviewError("invalid workflow scope")
        if set(plan["requirementRefs"] + plan["caseRefs"]) - set(materials):
            raise review.ReviewError("required review materials unavailable")
        if (set(versions) != {"A", "B"} or any(
                set(versions[r]) != {"modelVersion", "promptVersion"} or any(
                    not isinstance(v, str) or not v.strip() for v in versions[r].values())
                for r in ("A", "B"))):
            raise review.ReviewError("model and prompt versions required for both reviewers")
        target_ids = set(plan["sourceUnitRefs"] + plan["requirementRefs"])
        rule_ids = {r["id"] for r in rules}
        for key in keys:
            parts = {k: v for k, v in key.items() if k not in ("keyId", "applicability")}
            if (review._errors("reviewTargetKey", key) or key["keyId"] != review.digest(parts)
                    or key["planId"] != plan["id"] or key["profileId"] != plan["profileId"]
                    or key["targetId"] not in target_ids or key["ruleId"] not in rule_ids
                    or ("caseRef" in key and key["caseRef"] not in plan["caseRefs"])
                    or ("expectationRef" in key and "caseRef" not in key)):
                raise review.ReviewError("invalid Core target key")
        anchors = {uid: {k: unit[k] for k in ("artifactRef", "artifactHash", "startLine", "startColumn",
                   "endLine", "endColumn", "contentDigest") if k in unit} for uid, unit in units.items()}
        binding = dict(plan=plan, keys=keys, materials={k: v["digest"] for k, v in materials.items()},
                       versions=versions, anchors=anchors, rules=rules,
                       inputs=_input_digests(plan, keys, units, materials, rules))
        encoded = review.canonical(binding).decode("utf8")
        with closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT binding FROM plans WHERE id=?", (plan["id"],)).fetchone()
            if row and row["binding"] != encoded:
                raise review.ReviewError("saved workflow input differs; create a new plan")
            if not row:
                db.execute("INSERT INTO plans VALUES (?,?)", (plan["id"], encoded))
                db.executemany("INSERT INTO jobs(plan,target,role,state) VALUES (?,?,?,'pending')",
                               ((plan["id"], k["keyId"], role) for k in keys for role in ("A", "B")))
        return binding

    def run(self, plan, keys, units, materials, workers, versions, budget, *, rules=review.RULES, retry_failed=False):
        """Run at most budget role attempts. Workers receive peer-blind input only."""
        if type(budget) is not int or budget < 0 or set(workers) - {"A", "B"}:
            raise review.ReviewError("invalid execution budget or roles")
        binding = self.bind(plan, keys, units, materials, versions, rules)
        if not budget or not workers:
            return self.page(plan["id"])
        count = 0
        for index, key in enumerate(binding["keys"]):
            # A resumed run may have a long completed prefix. Skip it in
            # bounded reads and still check eligibility inside the write lock.
            if index % 256 == 0:
                targets = [k["keyId"] for k in binding["keys"][index:index+256]]
                slots = ",".join("?" for _ in targets)
                with closing(self._db()) as db:
                    ready = set(tuple(row) for row in db.execute(
                        f"""SELECT target,role FROM jobs WHERE plan=? AND target IN ({slots})
                          AND (state='pending' OR (state='failed' AND ?) OR (state='running' AND lease<?))""",
                        (plan["id"], *targets, bool(retry_failed), time.time())))
            payload = None
            for role in ("A", "B"):
                if count >= budget:
                    return self.page(plan["id"])
                if role not in workers or (key["keyId"], role) not in ready:
                    continue
                version = versions[role]
                token = uuid.uuid4().hex
                with closing(self._db()) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    row = db.execute("SELECT * FROM jobs WHERE plan=? AND target=? AND role=?",
                                     (plan["id"], key["keyId"], role)).fetchone()
                    eligible = row["state"] == "pending" or (retry_failed and row["state"] == "failed") or (
                        row["state"] == "running" and row["lease"] < time.time())
                    if not eligible:
                        continue
                    attempt = row["attempt"] + 1
                    if row["state"] == "running":
                        db.execute("UPDATE attempts SET metadata=? WHERE plan=? AND target=? AND role=? AND attempt=?",
                                   (json.dumps(dict(version, state="expired", inputDigest=binding["inputs"][key["keyId"]])),
                                    plan["id"], key["keyId"], role, row["attempt"]))
                    db.execute("UPDATE jobs SET state='running',attempt=?,token=?,lease=? WHERE plan=? AND target=? AND role=?",
                               (attempt, token, time.time() + 300, plan["id"], key["keyId"], role))
                    db.execute("INSERT INTO attempts VALUES (?,?,?,?,?)",
                               (plan["id"], key["keyId"], role, attempt, json.dumps(dict(
                                   version, state="running", inputDigest=binding["inputs"][key["keyId"]]))))
                count += 1
                metadata = dict(version, inputDigest=binding["inputs"][key["keyId"]], attempt=attempt)
                try:
                    if any(u.get("text") is None for u in units.values()):
                        state, output = "blocked", []
                        metadata["diagnostics"] = ["source units unavailable"]
                    else:
                        # Fresh copies prevent A from mutating B's input.
                        if payload is None:
                            payload = review.canonical(_input(plan, key, units, materials, rules))
                        raw = workers[role](json.loads(payload))
                        output = _check_findings(raw, key, units, plan, rules)
                        state = "done"
                        metadata["diagnostics"] = []
                    metadata["outputRef"] = review.digest(output)
                except Exception as exc:
                    state, output = "failed", []
                    metadata.update(diagnostics=[type(exc).__name__], outputRef=None)
                with closing(self._db()) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    changed = db.execute("""UPDATE jobs SET state=?,output=?,token=NULL,lease=NULL
                        WHERE plan=? AND target=? AND role=? AND token=?""",
                        (state, json.dumps(output, ensure_ascii=False), plan["id"], key["keyId"], role, token)).rowcount
                    if changed:
                        metadata["state"] = state
                        db.execute("UPDATE attempts SET metadata=? WHERE plan=? AND target=? AND role=? AND attempt=?",
                                   (json.dumps(metadata), plan["id"], key["keyId"], role, attempt))
        return self.page(plan["id"])

    def page(self, plan_id, offset=0, size=50, *, state="all", target_page=False, _binding=None):
        if (type(offset) is not int or offset < 0 or type(size) is not int or not 1 <= size <= 100
                or state not in ("all", "pending", "running", "done", "failed", "blocked")):
            raise review.ReviewError("invalid queue page")
        with closing(self._db()) as db:
            binding = _binding if _binding is not None else self._binding(db, plan_id)
            counts = dict(db.execute("SELECT state,COUNT(*) FROM jobs WHERE plan=? GROUP BY state", (plan_id,)).fetchall())
            # Keep both independent passes together when either pass matches.
            where = "j.plan=?"
            args = [plan_id]
            if state != "all":
                where += " AND EXISTS (SELECT 1 FROM jobs m WHERE m.plan=j.plan AND m.target=j.target AND m.state=?)"
                args.append(state)
            filtered, filtered_targets = db.execute(
                "SELECT COUNT(*),COUNT(DISTINCT j.target) FROM jobs j WHERE " + where, args).fetchone()
            total_targets = db.execute("SELECT COUNT(DISTINCT target) FROM jobs WHERE plan=?",
                                       (plan_id,)).fetchone()[0]
            if target_page:
                # Page by target so independent A/B passes never straddle a boundary.
                rows = db.execute("SELECT j.* FROM jobs j WHERE j.plan=? AND j.target IN "
                                  "(SELECT DISTINCT j.target FROM jobs j WHERE " + where +
                                  " ORDER BY j.target LIMIT ? OFFSET ?) ORDER BY j.target,j.role",
                                  (plan_id, *args, size, offset)).fetchall()
            else:
                rows = db.execute("SELECT j.* FROM jobs j WHERE " + where + " ORDER BY j.target,j.role LIMIT ? OFFSET ?",
                                  (*args, size, offset)).fetchall()
        needed = {r["target"] for r in rows}
        keys = {k["keyId"]: k for k in binding["keys"] if k["keyId"] in needed}
        items = [dict(targetKey=r["target"], key=keys[r["target"]], role=r["role"], state=r["state"], attempt=r["attempt"],
                      findings=json.loads(r["output"] or "[]")) for r in rows]
        total = sum(counts.values())
        page_total = filtered_targets if target_page else filtered
        return dict(plan=binding["plan"], counts=counts, items=items, total=total, filtered=filtered,
                    totalTargets=total_targets, filteredTargets=filtered_targets,
                    next=offset + size if offset + size < page_total else None,
                    state="awaiting_human_review" if counts.get("done", 0) == total else "partial",
                    autoApproved=False)

    def plans(self, snapshot_id, profile_id):
        """List plans, including stale ones, without exposing source text."""
        return self._catalog(snapshot_id, profile_id, None)[0]

    @staticmethod
    def _binding(db, plan_id):
        row = db.execute("SELECT binding FROM plans WHERE id=?", (plan_id,)).fetchone()
        if not row:
            raise review.ReviewError("unknown review plan")
        return json.loads(row["binding"])

    def _catalog(self, snapshot_id, profile_id, selected_id):
        """Stream summaries and retain only the selected binding for this request."""
        current_rules = review.rule_set_version()
        with closing(self._db()) as db:
            db.execute("BEGIN")
            counts = {}
            for plan_id, state, n in db.execute("SELECT plan,state,COUNT(*) FROM jobs GROUP BY plan,state"):
                counts.setdefault(plan_id, {})[state] = n
            result, selected = [], None
            try:
                rows = db.execute("""SELECT id, CASE WHEN id=? THEN binding
                                     ELSE json_extract(binding,'$.plan') END AS metadata
                                     FROM plans ORDER BY id""", (selected_id,))
                projected = True
            except sqlite3.OperationalError as error:
                if "no such function: json_extract" not in str(error):
                    raise
                rows = db.execute("SELECT id,binding AS metadata FROM plans ORDER BY id")
                projected = False
            for row in rows:
                data = json.loads(row["metadata"])
                if row["id"] == selected_id:
                    selected = data
                plan = data if projected and row["id"] != selected_id else data["plan"]
                result.append(dict(plan=plan, counts=counts.get(row["id"], {}), stale=(
                    plan["snapshotId"] != snapshot_id or plan["profileId"] != profile_id
                    or plan["ruleSetVersion"] != current_rules)))
        return result, selected

    def detail(self, plan_id, target_id, *, _binding=None):
        with closing(self._db()) as db:
            binding = _binding if _binding is not None else self._binding(db, plan_id)
            key = next((k for k in binding["keys"] if k["keyId"] == target_id), None)
            if not key:
                raise review.ReviewError("unknown review target")
            jobs = db.execute("SELECT * FROM jobs WHERE plan=? AND target=? ORDER BY role",
                              (plan_id, target_id)).fetchall()
            attempts = db.execute("SELECT role,attempt,metadata FROM attempts WHERE plan=? AND target=? "
                                  "ORDER BY role,attempt", (plan_id, target_id)).fetchall()
        sides = {r["role"]: dict(state=r["state"], findings=json.loads(r["output"] or "[]"))
                 for r in jobs}
        merged = review.integrate(sides["A"]["findings"], sides["B"]["findings"],
                                  issued_keys=[key], rules=binding["rules"])
        anchors = {a for side in sides.values() for f in side["findings"] for a in f["sourceAnchorRefs"]}
        if key["targetId"] in binding["anchors"]:
            anchors.add(key["targetId"])
        return dict(plan=binding["plan"], key=key, sides=sides, bundles=merged["bundles"],
                    anchors={a: binding["anchors"][a] for a in sorted(anchors)},
                    attempts=[dict(json.loads(r["metadata"]), role=r["role"], attempt=r["attempt"])
                              for r in attempts],
                    state="awaiting_human_review" if all(s["state"] == "done" for s in sides.values())
                    else "partial", autoApproved=False)


def review_view(model, path, *, plan_id=None, target_id=None, offset=0, queue_state="all"):
    """Read-only UI projection. Never opens a missing database or reads stale source."""
    if not Path(path).is_file():
        return dict(plans=[], state="empty")
    workflow = ReviewWorkflow(path, read_only=True)
    plans, binding = workflow._catalog(model.snapshot_id, model.profile, plan_id)
    if not plan_id:
        return dict(plans=plans)
    selected = next((p for p in plans if p["plan"]["id"] == plan_id), None)
    if selected is None:
        raise review.ReviewError("unknown review plan")
    if selected["stale"]:
        return dict(plans=plans, selected=selected, state="stale")
    if not target_id:
        return dict(plans=plans, selected=selected, queue=workflow.page(
            plan_id, offset, state=queue_state, target_page=True, _binding=binding))
    detail = workflow.detail(plan_id, target_id, _binding=binding)
    for uid, anchor in detail["anchors"].items():
        aid = anchor.get("artifactRef")
        source = model.sources.get(aid)
        anchor["text"] = None
        if (not source or aid in model.stale or source.hash != anchor.get("artifactHash")
                or model.records.get(aid, {}).get("artifactKind") != "spec"):
            continue
        try:
            first, last = anchor["startLine"], anchor["endLine"]
            if not 0 <= last - first < 192:
                continue
            lines = source.read(first, last - first + 1)
            lines[-1] = lines[-1][:anchor["endColumn"] - 1]
            lines[0] = lines[0][anchor["startColumn"] - 1:]
            text = "\n".join(lines)
            if text_digest(text) == anchor["contentDigest"]:
                anchor["text"] = text
        except (KeyError, IndexError, ValueError, OSError):
            continue
    return dict(plans=plans, selected=selected, detail=detail)
