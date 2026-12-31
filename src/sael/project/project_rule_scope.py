"""EXT-109 candidate: project rule pack scope/version resolution (deterministic, no I/O)."""
from datetime import datetime, timezone


def _utc(text):
    if not isinstance(text, str) or not text.endswith("Z"):
        raise ValueError("timestamp must be UTC 'Z' form")
    return datetime.fromisoformat(text[:-1] + "+00:00").astimezone(timezone.utc)


def select_targets(profile, instances, allowed_profile, instance):
    if instances is None:
        return {"status": "unknown_scope", "targets": []}
    if profile != allowed_profile:
        return {"status": "no_targets", "targets": []}
    hit = sorted(i["path"] for i in instances if i["path"] == instance)
    return {"status": "ok" if hit else "no_targets", "targets": hit}


def check_override(locked, parent_digest, override_parent_digest, approved, subset):
    if locked:
        return "override_locked"
    if not isinstance(parent_digest, str) or not parent_digest or parent_digest != override_parent_digest:
        return "override_parent_mismatch"
    if approved is not True:
        return "override_unapproved"
    if subset is not True:
        return "override_scope_unproven"
    return "override_adopted"


def waiver_state(waiver, scope, checked_at):
    if not waiver or waiver.get("approved") is not True:
        return "none"
    if not scope or waiver.get("scope") != scope:
        return "scope_mismatch"
    if _utc(checked_at) >= _utc(waiver.get("expiry")):
        return "expired"
    return "active"


def gate(assessment, state):
    """A waiver changes only the gate; the assessment itself is never rewritten."""
    if assessment in ("pass", "not_applicable"):
        return "open"
    return "waived" if state == "active" else "blocking"


def freshness(old, current):
    keys = ("snapshot", "profile", "ruleDigest", "observedDigest")
    same = all(isinstance(old.get(k), str) and old[k] and old[k] == current.get(k) for k in keys)
    return {"freshness": "current" if same else "stale"}


def resolve_packs(packs, adopted, project, profile, now):
    """Classify each pack record for (project, profile).

    adopted is the caller's pin map for this project and profile. A pin can
    contain revision and digest, or be a legacy digest if it identifies exactly
    one revision. Ambiguous and conflicting revisions are never applied.
    """
    packs = list(packs)
    revisions = {}
    digest_revisions = {}
    pin_counts = {}
    for p in packs:
        if p.get("project") != project:
            continue
        key = (p["packId"], p["revision"])
        revisions.setdefault(key, set()).add(p["digest"])
        digest_revisions.setdefault((p["packId"], p["digest"]), set()).add(p["revision"])
        exact = (p['packId'], p['revision'], p['digest'])
        pin_counts[exact] = pin_counts.get(exact, 0) + 1
    out = []
    for p in sorted(packs, key=lambda p: (p["packId"], p["revision"], p["digest"])):
        pin = adopted.get(p["packId"])
        if p.get("project") != project:
            status = "out_of_scope"
        elif (not isinstance(p.get('profiles'), (list, tuple, set)) or not p['profiles']
              or any(not isinstance(v, str) or not v for v in p['profiles'])):
            status = "unknown_scope"
        elif profile not in p["profiles"]:
            status = "out_of_scope"
        elif p.get("state") != "approved":
            status = "not_approved"
        elif pin is None:
            status = "not_adopted"
        elif len(revisions[(p["packId"], p["revision"])]) != 1:
            status = "revision_conflict"
        elif pin_counts[(p['packId'], p['revision'], p['digest'])] != 1:
            status = 'duplicate_pack'
        elif isinstance(pin, dict) and (pin.get("revision"), pin.get("digest")) != (p["revision"], p["digest"]):
            status = "version_mismatch"
        elif isinstance(pin, str) and pin != p["digest"]:
            status = "version_mismatch"
        elif isinstance(pin, str) and len(digest_revisions[(p["packId"], p["digest"])]) != 1:
            status = "version_ambiguous"
        elif not isinstance(pin, (str, dict)):
            status = "version_mismatch"
        else:
            status = "applied"
        entry = {"packId": p["packId"], "revision": p["revision"], "digest": p["digest"], "status": status}
        if p.get("waiver") is not None:
            scope = {"project": project, "profile": profile, "revision": p["revision"], "digest": p["digest"]}
            entry["waiverState"] = (waiver_state(p["waiver"], scope, now) if status == "applied"
                                    else "scope_mismatch")
        out.append(entry)
    return out


def resolve_pack_graph(packs, roots, project, profile):
    """Resolve exact approved parent pins. A broken DAG blocks the entire plan.

    Pins are objects with packId, revision and digest. Parent references use
    the same shape in each pack's parents list. No revision is selected by order.
    """
    def pin(value):
        if not isinstance(value, dict):
            return None
        name, rev, digest = (value.get(k) for k in ('packId', 'revision', 'digest'))
        if not isinstance(name, str) or not name or type(rev) is not int or rev < 1 or not isinstance(digest, str) or not digest:
            return None
        return name, rev, digest

    index, errors = {}, []
    for pack in packs:
        if not isinstance(pack, dict) or pack.get('project') != project:
            continue
        key = pin(pack)
        if key is None:
            continue
        index.setdefault(key, []).append(pack)
    selected, active, done, order = {}, set(), set(), []
    stack = [(p, False) for p in reversed(list(roots))]
    while stack:
        raw, leaving = stack.pop()
        key = pin(raw)
        if key is None:
            errors.append('invalid_pin')
            continue
        if leaving:
            active.discard(key)
            done.add(key)
            order.append(key)
            continue
        if key in active:
            errors.append('inheritance_cycle:' + key[0])
            continue
        if key in done:
            continue
        if key[0] in selected and selected[key[0]] != key:
            errors.append('revision_conflict:' + key[0])
            continue
        selected[key[0]] = key
        matches = index.get(key, [])
        if len(matches) != 1:
            errors.append(('missing_pack:' if not matches else 'duplicate_pack:') + key[0])
            continue
        pack = matches[0]
        if (pack.get('project') != project or pack.get('state') != 'approved'
                or not isinstance(pack.get('profiles'), (list, tuple, set)) or profile not in pack['profiles']):
            errors.append('pack_not_applicable:' + key[0])
            continue
        parents = pack.get('parents', [])
        if not isinstance(parents, list):
            errors.append('invalid_parents:' + key[0])
            continue
        active.add(key)
        stack.append((raw, True))
        stack.extend((parent, False) for parent in reversed(parents))
    return dict(status='blocked' if errors else 'resolved', errors=sorted(set(errors)),
                packs=[] if errors else [dict(packId=k[0], revision=k[1], digest=k[2]) for k in order])


def resolve_targets(selector, inventory, *, project, profile, snapshot):
    """Resolve explicit selectors against one pinned elaboration inventory.

    Missing fields and incomplete inventories cannot establish an empty scope.
    Selectors are exact sets, combined with AND; no name or path inference.
    """
    fields = {'instancePaths': 'path', 'moduleRefs': 'moduleRef', 'roles': 'role', 'interfaceRefs': 'interfaceRef'}
    if (not all(isinstance(v, str) and v for v in (project, profile, snapshot))
            or not isinstance(selector, dict) or not set(selector).intersection(fields) or set(selector) - set(fields) - {'profiles'}
            or not isinstance(inventory, dict) or inventory.get('project') != project
            or inventory.get('profile') != profile or inventory.get('snapshot') != snapshot):
        return dict(status='unknown_scope', targets=[])
    if any(not isinstance(v, (list, tuple, set)) or not v or
           not all(isinstance(x, str) and x for x in v) for v in selector.values()):
        return dict(status='unknown_scope', targets=[])
    if 'profiles' in selector and profile not in selector['profiles']:
        return dict(status='no_targets', targets=[])
    rows = inventory.get('instances')
    if not isinstance(rows, list):
        return dict(status='unknown_scope', targets=[])
    targets, seen, unknown = [], set(), inventory.get('complete') is not True
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('path'), str) or not row['path'] or row['path'] in seen:
            unknown = True
            continue
        if any(key in row and row[key] != value
               for key, value in (('project', project), ('profile', profile), ('snapshot', snapshot))):
            unknown = True
            continue
        seen.add(row['path'])
        checks = [(row.get(field), selector[key]) for key, field in fields.items() if key in selector]
        if any(isinstance(value, str) and value not in allowed for value, allowed in checks):
            continue
        if any(not isinstance(value, str) or not value for value, _ in checks):
            unknown = True
            continue
        targets.append(dict(row, project=project, profile=profile, snapshot=snapshot))
    return dict(status='unknown_scope' if unknown else 'ok' if targets else 'no_targets',
                targets=sorted(targets, key=lambda row: row['path']))
