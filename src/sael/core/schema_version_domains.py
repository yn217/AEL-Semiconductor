"""Version-domain checks for the candidate migration contract in docs/94 §8.1."""

VERSION_DOMAINS = ("recordSchemaVersion", "projectSchemaVersion", "apiMajor",
                   "indexFormatVersion", "uiSettingsFormatVersion")


def validate_versions(versions):
    if not isinstance(versions, dict):
        return ["versions must be an object"]
    errors = ["missing " + k for k in VERSION_DOMAINS if k not in versions]
    errors += ["unknown " + str(k) for k in versions if k not in VERSION_DOMAINS]
    errors += ["invalid " + k for k in VERSION_DOMAINS if k in versions
               and (type(versions[k]) is not int or versions[k] < 1)]
    return errors


def version_changes(source, target, *, compatibility=None):
    """Report separate version domains. Compatibility requires an explicit assessment."""
    errors = validate_versions(source) + validate_versions(target)
    if errors:
        return dict(status="unknown", changes={}, diagnostics=errors)
    if compatibility not in (None, "minor", "major", "unknown"):
        raise ValueError("invalid compatibility classification")
    changes = {k: dict(source=source[k], target=target[k]) for k in VERSION_DOMAINS
               if source[k] != target[k]}
    if any(v["target"] < v["source"] for v in changes.values()):
        return dict(status="unsupported_downgrade", changes=changes, compatibility="unknown", diagnostics=[])
    return dict(status="changed" if changes else "unchanged", changes=changes,
                compatibility=compatibility or "unknown", diagnostics=[],
                rebuildIndex="indexFormatVersion" in changes,
                migrateCanonical=bool(set(changes) & {"recordSchemaVersion", "projectSchemaVersion"}))


def step_description(step_id, transform_version, target_kind, pre_invariants, post_invariants, reversible):
    """Build the candidate step descriptor only from explicit transformation metadata."""
    fields = (step_id, transform_version, target_kind)
    if not all(isinstance(v, str) and v.strip() for v in fields):
        raise ValueError("step identity, version and target kind are required")
    for invariants in (pre_invariants, post_invariants):
        if not isinstance(invariants, (list, tuple)) or not invariants or not all(
                isinstance(v, str) and v.strip() for v in invariants):
            raise ValueError("explicit pre/post invariants are required")
    if type(reversible) is not bool and reversible != "unknown":
        raise ValueError("reversibility must be boolean or unknown")
    return dict(id=step_id, transformVersion=transform_version, targetKind=target_kind,
                preInvariants=list(pre_invariants), postInvariants=list(post_invariants),
                reversible=reversible)
