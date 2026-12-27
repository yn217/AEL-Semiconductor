"""EXT-160 source-version adapter for local, read-only judgment previews."""
import json

from sael.ai.ai_judgment_freshness import judgment_freshness, reask_candidate

SOURCE_KINDS = frozenset(("spec", "rtl", "pattern", "configuration", "rule"))


def _ref_key(ref):
    kind, name = ref
    if kind not in SOURCE_KINDS or not isinstance(name, str) or not name.strip():
        raise ValueError("Invalid source reference")
    return json.dumps([kind, name], ensure_ascii=True, separators=(",", ":"))


def pin_judgment(judgment_id, snapshot_id, required_refs, versions):
    """Pin only the source references required by the judgment's trace."""
    if not all(isinstance(x, str) and x.strip() for x in (judgment_id, snapshot_id)):
        raise ValueError("Judgment and snapshot are required")
    dependencies = {}
    for ref in required_refs:
        key = _ref_key(ref)
        version = versions.get(tuple(ref))
        dependencies[key] = version if isinstance(version, str) and version.strip() else None
    return {"id": judgment_id, "snapshot": snapshot_id, "dependencies": dependencies}


def preview_judgment_freshness(judgment, current_versions):
    """Return display state and an unsent draft while preserving the old judgment."""
    current = {_ref_key(ref): version for ref, version in current_versions.items()}
    result = judgment_freshness(judgment, current)
    return {"freshness": result, "reask": reask_candidate(judgment, current),
            "approval": "none", "executionEvidence": "none", "sent": False}
