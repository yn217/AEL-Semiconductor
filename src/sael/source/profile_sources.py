"""Append registered RTL to a profile without rewriting unrelated configuration."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

import yaml
import model_loader as loader
from project_write_lock import publication_lock
from source_index import Changed, open_source
from sael.integration.security_confidentiality import open_checked


def _config_bytes(model):
    with open_checked(model.root, "sael.project.yaml") as stream:
        data = stream.read(loader.SIDECAR_LIMIT + 1)
    if len(data) > loader.SIDECAR_LIMIT:
        raise ValueError("Project configuration too large")
    return data


def _append_text(data, profile_id, paths):
    # YAML node marks also support JSON documents. Preserve all surrounding text.
    text = data.decode("utf-8")
    tree = yaml.compose(text, Loader=yaml.SafeLoader)

    def field(node, key):
        return next(value for name, value in node.value if name.value == key)

    profiles = field(tree, "profiles")
    profile = next(p for p in profiles.value if field(p, "id").value == profile_id)
    sources = field(profile, "orderedSources")
    if not isinstance(sources, yaml.SequenceNode):
        raise ValueError("orderedSources must be a sequence")
    if sources.flow_style:
        end = sources.end_mark.index - 1
        if text[end] != "]":
            raise ValueError("Unsupported source list format")
        insertion = (", " if sources.value else "") + ", ".join(json.dumps(p, ensure_ascii=False) for p in paths)
    else:
        if not sources.value:
            raise ValueError("Unsupported empty block sequence")
        last = sources.value[-1]
        line_end = text.find("\n", last.end_mark.index)
        end = len(text) if line_end < 0 else line_end + 1
        newline = "\r\n" if "\r\n" in text else "\n"
        indent = " " * sources.start_mark.column
        insertion = (newline if line_end < 0 else "") + "".join(
            indent + "- " + json.dumps(p, ensure_ascii=False) + newline for p in paths)
    return (text[:end] + insertion + text[end:]).encode("utf-8")


def plan(model, names):
    if not 1 <= len(names) <= 32 or len(set(names)) != len(names):
        raise ValueError("Select 1 to 32 distinct registered RTL paths")
    data = _config_bytes(model)
    profile = model.profiles[model.profile]
    old = profile["orderedSources"]
    artifacts = {}
    for artifact in model.by_kind["Artifact"]:
        artifacts.setdefault(artifact["path"], []).append(artifact)
    hashes = {}
    roots = [loader.safe_path(model.root, p) for p in model.config["roots"]["rtl"]]
    for name in names:
        path = loader.safe_path(model.root, name)
        relative = path.relative_to(model.root).as_posix()
        candidates = artifacts.get(relative, [])
        if (relative != name or not path.is_file() or model.ignored(path)
                or path.suffix.lower() not in {".sv", ".v", ".svh", ".vh"}
                or not any(path.is_relative_to(root) for root in roots)
                or len(candidates) != 1 or candidates[0]["artifactKind"] != "rtl"
                or model.profile not in candidates[0].get("profiles", [])):
            raise ValueError("Not a registered RTL source in this profile: " + name)
        source_hash = open_source(path).hash
        if candidates[0].get("contentHash") != source_hash:
            raise Changed("Refresh the registered source first: " + name)
        hashes[name] = source_hash
    added = [p for p in names if p not in old]
    updated = _append_text(data, model.profile, added) if added else data
    parsed = loader.parse_object(updated, Path("sael.project.yaml"))
    loader.validate(parsed, project=True)
    expected = dict(model.config)
    expected["profiles"] = [dict(p, orderedSources=old + added) if p["id"] == model.profile else p
                            for p in model.config["profiles"]]
    if parsed != expected:
        raise ValueError("Configuration cannot be safely edited in this format")
    report = dict(snapshotId=model.snapshot_id, profileId=model.profile, before=old, after=old + added,
                  added=added, sourceHashes=hashes, configHash=hashlib.sha256(data).hexdigest())
    report["planDigest"] = loader.digest(report)
    return report, data, updated


def apply(model, names, snapshot, digest):
    with publication_lock(model.root):
        if model.snapshot_id != snapshot or model.fatal:
            raise Changed("Snapshot changed or project is invalid")
        report, original, updated = plan(model, names)
        if report["planDigest"] != digest:
            raise Changed("Profile preview changed")
        current = loader.load(model.root, model.profile, previous=model, verify=True)
        if current.snapshot_id != snapshot or plan(current, names)[0] != report:
            raise Changed("Project changed during profile update")
        if updated == original:
            return report
        path = loader.safe_path(model.root, "sael.project.yaml")
        fd, tmp = tempfile.mkstemp(prefix=".sael-profile-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(updated)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(tmp, path.stat().st_mode)
            if _config_bytes(model) != original:
                raise Changed("Project configuration changed")
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        return report
