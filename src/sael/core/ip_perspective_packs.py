"""SEC-006 candidate: IP-specific extraction perspective packs.

Pure data and counting logic; no AI, network or pack-defined code. IP
attribution comes only from a human-confirmed manifest, never from RTL or AI.
Pack questions never fix a design behaviour; results without evidence stay
undetermined candidates.
"""

from sael.project.resources import RESOURCE_ROOT
from hashlib import sha256
import json
from pathlib import Path

PACK_FILE = RESOURCE_ROOT / "ip_packs/ip-perspective-packs-v1.json"
COMMON_PACK = "COMMON"
PACK_KEYS = {"packId", "revision", "extends", "applicability", "perspectives", "enabled", "source", "protocolVersion"}
PERSPECTIVE_KEYS = {"id", "question", "condition", "related", "requiredEvidence", "negativeExamples",
                    "positiveExamples", "source"}
APPLICABILITY_KEYS = {"ipKinds", "profiles"}
EXPLICIT_CLASSES = {"project_text", "standard"}


def load_packs(path=PACK_FILE):
    data = json.loads(Path(path).read_text("utf8"))
    packs = {}
    for pack in data["packs"]:
        if pack["packId"] in packs:
            raise ValueError("duplicate packId: " + pack["packId"])
        pack = dict(pack)
        for p in pack["perspectives"]:
            p.setdefault("requiredEvidence", ["sourceLocator"])
        packs[pack["packId"]] = pack
    return packs


def validate_packs(packs, perspectives_per_pack=None):
    """Return a list of error strings; empty means the registry is consistent."""
    if not isinstance(packs, dict):
        return ["packs must be an object"]
    structural = []
    for pack_id, pack in packs.items():
        if not isinstance(pack_id, str) or not pack_id or not isinstance(pack, dict):
            structural.append("pack id and object required")
            continue
        if (not isinstance(pack.get("extends", []), list)
                or any(not isinstance(dep, str) or not dep for dep in pack.get("extends", []))):
            structural.append(f"{pack_id}: extends must be a list of ids")
        if not isinstance(pack.get("applicability"), dict):
            structural.append(f"{pack_id}: applicability must be an object")
        if not isinstance(pack.get("perspectives"), list) or any(not isinstance(p, dict) for p in pack["perspectives"]):
            structural.append(f"{pack_id}: perspectives must be a list of objects")
    if structural:
        return structural
    errors, seen = [], {}
    for pack_id, pack in packs.items():
        extra = set(pack) - PACK_KEYS
        if extra:
            errors.append(f"{pack_id}: unsupported keys {sorted(extra)}")
        if pack.get("packId") != pack_id:
            errors.append(f"{pack_id}: key does not match packId")
        if not isinstance(pack.get("revision"), int) or isinstance(pack.get("revision"), bool) or pack["revision"] < 1:
            errors.append(f"{pack_id}: revision must be a positive integer")
        for dep in pack.get("extends", []):
            if dep != COMMON_PACK and dep not in packs:
                errors.append(f"{pack_id}: unknown dependency {dep}")
        applicability = pack.get("applicability", {})
        if (set(applicability) - APPLICABILITY_KEYS or not applicability.get("ipKinds")
                or any(not isinstance(v, list) or any(not isinstance(x, str) or not x.strip() for x in v)
                       for v in applicability.values())):
            errors.append(f"{pack_id}: applicability needs ipKinds and only {sorted(APPLICABILITY_KEYS)}")
        if perspectives_per_pack is not None and len(pack["perspectives"]) != perspectives_per_pack:
            errors.append(f"{pack_id}: expected {perspectives_per_pack} perspectives")
        for key in ("source", "protocolVersion"):
            if key in pack and not (isinstance(pack[key], str) and pack[key].strip()):
                errors.append(f"{pack_id}: {key} must be a non-empty string")
        for p in pack["perspectives"]:
            pid = p.get("id")
            if not isinstance(pid, str) or not pid.strip():
                errors.append(f"{pack_id}: perspective id must be a non-empty string")
                continue
            for key in ("positiveExamples", "negativeExamples", "related"):
                if key in p and not (isinstance(p[key], list) and all(isinstance(x, str) for x in p[key])):
                    errors.append(f"{pid}: {key} must be a list of strings")
            if "source" in p and not (isinstance(p["source"], str) and p["source"].strip()):
                errors.append(f"{pid}: source must be a non-empty string")
            if set(p) - PERSPECTIVE_KEYS:
                errors.append(f"{pid}: unsupported keys {sorted(set(p) - PERSPECTIVE_KEYS)}")
            if not isinstance(p.get("question"), str) or not p["question"].strip():
                errors.append(f"{pid}: empty question")
            if not (isinstance(p.get("requiredEvidence"), list) and p["requiredEvidence"]
                    and all(isinstance(v, str) and v.strip() for v in p["requiredEvidence"])):
                errors.append(f"{pid}: requiredEvidence is required")
            if pid in seen:
                errors.append(f"{pid}: duplicate id (also in {seen[pid]})")
            seen[pid] = pack_id
    # Inheritance cycles cannot define a finite set of perspectives.
    visited, active = set(), set()
    for root in packs:
        if root in visited:
            continue
        stack = [(root, False)]
        while stack:
            node, exiting = stack.pop()
            if exiting:
                active.discard(node)
                visited.add(node)
            elif node in active:
                errors.append(f"{node}: inheritance cycle")
            elif node not in visited and node in packs:
                active.add(node)
                stack.append((node, True))
                stack.extend((dep, False) for dep in packs[node].get("extends", []) if dep in packs)
    return errors


def question_digest(perspective):
    body = json.dumps([perspective["question"], perspective.get("condition")], ensure_ascii=False, sort_keys=True)
    return sha256(body.encode("utf8")).hexdigest()[:16]


def _enabled(packs):
    return {k: v for k, v in packs.items() if v.get("enabled", True)}


def resolve_perspectives(pack, scope):
    """Split a pack's perspectives for a scope into applicable, undetermined, excluded."""
    applicable, undetermined, excluded = [], [], []
    profiles = set(scope.get("profiles") or [])
    for p in pack["perspectives"]:
        wanted = (p.get("condition") or {}).get("profile")
        if wanted is None or wanted in profiles:
            applicable.append(p)
        elif not profiles:
            undetermined.append(p)
        else:
            excluded.append((p, f"profile {wanted} not declared; scope profiles {sorted(profiles)}"))
    return applicable, undetermined, excluded


def effective_kinds(scope):
    """IP kinds plus declared interface kinds (e.g. a DMA with an AXI interface also gets the AXI pack)."""
    kinds = list(scope.get("ipKinds") or [])
    kinds += [i["kind"] for i in scope.get("interfaces") or [] if i.get("kind")]
    return set(kinds)


def packs_for_scope(scope, packs):
    kinds = effective_kinds(scope)
    return [p for p in _enabled(packs).values() if kinds & set(p["applicability"]["ipKinds"])]


def scope_issues(scopes, packs, document_scope_ids=()):
    """Detect unattributed, unconfirmed, multiply attributed, unsupported and unmanifested scopes."""
    known = {k for p in _enabled(packs).values() for k in p["applicability"]["ipKinds"]}
    issues, listed = [], set()
    for s in scopes:
        listed.add(s["scopeId"])
        kinds = s.get("ipKinds") or []
        if not kinds:
            issues.append({"scopeId": s["scopeId"], "issue": "unattributed"})
        elif s.get("status") != "confirmed":
            issues.append({"scopeId": s["scopeId"], "issue": "unconfirmed"})
        if len(kinds) > 1:
            issues.append({"scopeId": s["scopeId"], "issue": "multi_attribution", "ipKinds": list(kinds)})
        missing = [k for k in kinds if k not in known]
        if missing:
            issues.append({"scopeId": s["scopeId"], "issue": "unsupported_ip", "ipKinds": missing})
        for i in s.get("interfaces") or []:
            if i.get("kind") not in known:
                issues.append({"scopeId": s["scopeId"], "issue": "unsupported_interface", "interface": i.get("name")})
            elif not i.get("protocolVersion"):
                issues.append({"scopeId": s["scopeId"], "issue": "protocol_version_unpinned", "interface": i.get("name")})
    issues += [{"scopeId": d, "issue": "not_in_manifest"} for d in document_scope_ids if d not in listed]
    return issues


def _confirmed(scope):
    return scope.get("status") == "confirmed"


def scope_plan(scope, packs, common_ids):
    """Per-scope perspective rows (not per occurrence); keeps the common perspectives."""
    rows = [{"packId": COMMON_PACK, "revision": 1, "perspectiveId": c, "state": "applicable"} for c in common_ids]
    exclusions = []
    if _confirmed(scope):
        for pack in packs_for_scope(scope, packs):
            applicable, undetermined, excluded = resolve_perspectives(pack, scope)
            for p, state in [(p, "applicable") for p in applicable] + [(p, "undetermined") for p in undetermined]:
                rows.append({"packId": pack["packId"], "revision": pack["revision"], "perspectiveId": p["id"], "state": state})
            exclusions += [{"scopeId": scope["scopeId"], "packId": pack["packId"], "perspectiveId": p["id"],
                            "reason": why, "approval": "pending"} for p, why in excluded]
    return _apply_equivalences(rows, scope), exclusions


def _apply_equivalences(rows, scope):
    """Merge rows only for equivalence groups carrying a named approver and a reason."""
    drop, used = {}, set()
    available = {(r["packId"], r["perspectiveId"]) for r in rows}
    for group in scope.get("equivalences") or []:
        if not all(isinstance(group.get(k), str) and group[k].strip() for k in ("approvedBy", "reason")):
            continue
        members = group.get("members", [])
        if (not isinstance(members, list) or len(members) < 2 or any(
                not isinstance(k, (list, tuple)) or len(k) != 2
                or not all(isinstance(v, str) for v in k) for k in members)):
            raise ValueError("equivalence needs valid pack/perspective pairs")
        keys = [tuple(k) for k in members]
        if len(set(keys)) != len(keys) or not set(keys) <= available or used.intersection(keys):
            raise ValueError("equivalence members must be distinct, applicable and in only one group")
        used.update(keys)
        for k in keys[1:]:
            drop[k] = keys[0]
    if not drop:
        return rows
    merged = []
    for r in rows:
        key = (r["packId"], r["perspectiveId"])
        if key not in drop:
            merged.append(r)
    for r in merged:
        sources = [list(k) for k, head in drop.items() if head == (r["packId"], r["perspectiveId"])]
        if sources:
            r["mergedFrom"] = sources
    return merged


def validate_manifest(manifest, packs):
    """Errors for a human-maintained manifest; AI-proposed scopes must say so and stay unconfirmed."""
    errors, ids = [], set()
    declared_ids = {s.get("scopeId") for s in manifest.get("scopes", [])}
    for s in manifest.get("scopes", []):
        sid = s.get("scopeId")
        if not sid or sid in ids:
            errors.append(f"{sid}: scopeId missing or duplicate")
        ids.add(sid)
        if s.get("status") not in ("confirmed", "ai_candidate", "unconfirmed"):
            errors.append(f"{sid}: status must be confirmed, ai_candidate or unconfirmed")
        if s.get("status") == "confirmed" and not s.get("confirmedBy"):
            errors.append(f"{sid}: confirmed scope needs confirmedBy")
        parent = s.get("parent")
        if parent is not None and parent not in declared_ids:
            errors.append(f"{sid}: unknown parent {parent}")
        for i in s.get("interfaces") or []:
            if not i.get("name") or not i.get("kind"):
                errors.append(f"{sid}: interface needs name and kind")
        for g in s.get("equivalences") or []:
            if not (g.get("approvedBy") and g.get("reason")) or len(g.get("members", [])) < 2:
                errors.append(f"{sid}: equivalence needs >=2 members, approvedBy and reason")
        if s.get("equivalences") and s.get("status") == "confirmed":
            try:
                from sael.analysis.extraction_perspectives import common_library
                scope_plan(s, packs, common_library()["perspectives"])
            except (ValueError, TypeError, KeyError) as exc:
                errors.append(f"{sid}: {exc}")
    return errors


def save_manifest(path, manifest, packs):
    errors = validate_manifest(manifest, packs)
    if errors:
        raise ValueError("; ".join(errors))
    Path(path).write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True), "utf8")


def load_manifest(path, packs):
    manifest = json.loads(Path(path).read_text("utf8"))
    errors = validate_manifest(manifest, packs)
    if errors:
        raise ValueError("; ".join(errors))
    return manifest


def scope_tree(manifest):
    """IP hierarchy as {scopeId: [child scopeIds]} from the manifest's parent links."""
    tree = {s["scopeId"]: [] for s in manifest["scopes"]}
    for s in manifest["scopes"]:
        if s.get("parent") in tree:
            tree[s["parent"]].append(s["scopeId"])
    return tree


def pack_digest(pack):
    return sha256(json.dumps(pack, ensure_ascii=False, sort_keys=True).encode("utf8")).hexdigest()[:16]


class PackHistory:
    """Append-only store of pack revisions and approved/pending changes; never overwrites old revisions."""

    def __init__(self, path):
        self.path = Path(path)
        self.data = json.loads(self.path.read_text("utf8")) if self.path.exists() else {"revisions": [], "changes": []}

    def _save(self):
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1, sort_keys=True), "utf8")

    def record(self, packs):
        pending = []
        known = {(r["packId"], r["revision"]): r["digest"] for r in self.data["revisions"]}
        for pack in packs.values():
            digest = pack_digest(pack)
            key = (pack["packId"], pack["revision"])
            if key in known:
                if known[key] != digest:
                    raise ValueError(f"{pack['packId']} revision {pack['revision']} changed without a new revision")
            else:
                known[key] = digest
                pending.append({"packId": pack["packId"], "revision": pack["revision"],
                                "digest": digest, "snapshot": json.loads(json.dumps(pack))})
        self.data["revisions"].extend(pending)
        self._save()

    def preserves(self, packs):
        have = {(r["packId"], r["revision"]): r["digest"] for r in self.data["revisions"]}
        return all(have.get((p["packId"], p["revision"])) == pack_digest(p) for p in packs.values())

    def propose(self, old_packs, new_packs, scopes, common_ids, reason):
        if not reason or not reason.strip():
            raise ValueError("reason is required")
        self.record(old_packs)
        preview = change_preview(old_packs, new_packs, scopes, common_ids, reason, history=self)
        entry = {"changeId": len(self.data["changes"]) + 1, "status": "pending", "preview": preview,
                 "newRevisions": {k: v["revision"] for k, v in new_packs.items()},
                 "newDigests": {k: pack_digest(v) for k, v in new_packs.items()}}
        self.data["changes"].append(entry)
        self._save()
        return entry

    def decide(self, change_id, approver, approve, new_packs=None):
        if not approver or not approver.strip():
            raise ValueError("approver is required")
        entry = next((c for c in self.data["changes"] if c["changeId"] == change_id), None)
        if entry is None or entry["status"] != "pending":
            raise ValueError("change is not pending")
        if approve:
            if new_packs is None:
                raise ValueError("new_packs required to approve")
            if entry.get("newDigests") != {k: pack_digest(v) for k, v in new_packs.items()}:
                raise ValueError("approved packs do not match the proposed change")
            self.record(new_packs)
        entry["status"] = "approved" if approve else "rejected"
        entry["decidedBy"] = approver
        self._save()
        return entry


def obligation_count(scopes, packs, common_ids):
    """Total obligations without expanding the occurrence x perspective product."""
    total = 0
    for s in scopes:
        rows, _ = scope_plan(s, packs, common_ids)
        total += len(rows) * len(s["occurrences"])
    return total


def requirement_count(scopes):
    """Distinct source occurrences; several perspectives or scopes never double count."""
    return len({o for s in scopes for o in s["occurrences"]})


def iter_obligations(scopes, packs, common_ids):
    for s in scopes:
        rows, _ = scope_plan(s, packs, common_ids)
        for occurrence in s["occurrences"]:
            for r in rows:
                yield (s["scopeId"], occurrence, r["packId"], r["revision"], r["perspectiveId"])


def summarize(scopes, packs, common_ids, results, perspective_filter=None):
    """Per-perspective state counts. The filter narrows rows only, never the denominator."""
    table = {}
    for s in scopes:
        rows, _ = scope_plan(s, packs, common_ids)
        for r in rows:
            cell = table.setdefault((r["packId"], r["revision"], r["perspectiveId"]),
                                    {"total": 0, "states": {}})
            cell["total"] += len(s["occurrences"])
    for key, state in results.items():
        cell = table.get(key[2:])
        if cell is not None:
            cell["states"][state] = cell["states"].get(state, 0) + 1
    out = []
    for (pack_id, revision, pid), cell in sorted(table.items()):
        if perspective_filter and pid not in perspective_filter:
            continue
        recorded = sum(cell["states"].values())
        out.append({"packId": pack_id, "revision": revision, "perspectiveId": pid, "total": cell["total"],
                    "unprocessed": cell["total"] - recorded, **{k: cell["states"].get(k, 0) for k in
                    ("uncertain", "contradiction", "unapproved")}})
    return {"totalObligations": obligation_count(scopes, packs, common_ids), "rows": out}


def classify_result(result):
    """Only a located project/standard statement is explicit; the rest stays a candidate."""
    located = bool(result.get("sourceLocator"))
    if result.get("classification") in EXPLICIT_CLASSES and located and result.get("answer"):
        return "explicit_" + result["classification"]
    return "undetermined_candidate"


def change_preview(old_packs, new_packs, scopes, common_ids, reason, history=None):
    """Obligation delta between two registries. Old-revision evidence is kept, never overwritten."""
    def index(packs):
        idx = {}
        for s in scopes:
            for pack in packs_for_scope(s, packs) if _confirmed(s) else []:
                applicable, undetermined, _ = resolve_perspectives(pack, s)
                for p in applicable + undetermined:
                    idx[(s["scopeId"], pack["packId"], p["id"])] = (pack["revision"], question_digest(p), len(s["occurrences"]))
        return idx
    old, new = index(_enabled(old_packs)), index(_enabled(new_packs))
    added = sum(new[k][2] for k in new.keys() - old.keys())
    removed = sum(old[k][2] for k in old.keys() - new.keys())
    reusable = reanalyze = 0
    for k in old.keys() & new.keys():
        if old[k][:2] == new[k][:2]:
            continue
        if old[k][1] == new[k][1]:
            reusable += new[k][2]
        else:
            reanalyze += new[k][2]
    return {"reason": reason, "approval": "pending", "added": added, "removed": removed,
            "revisionOnlyReusable": reusable, "needsReanalysis": reanalyze,
            "oldRevisionsPreserved": history is not None and history.preserves(old_packs)}

def indexed_obligations(scopes, packs, common_ids):
    """Return the exact SEC-036 ordinal index for the same order as iter_obligations."""
    from .obligation_index import ObligationIndex
    def partitions():
        for scope in scopes:
            rows, _ = scope_plan(scope, packs, common_ids)
            yield (scope["scopeId"], scope["occurrences"],
                   [(r["packId"], r["revision"], r["perspectiveId"]) for r in rows])
    return ObligationIndex(partitions())
