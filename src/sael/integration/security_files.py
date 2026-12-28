"""Bounded input handling and checked sidecar writes for docs/97 §8.2."""
import hashlib
import json
import math
import os
import stat
from pathlib import PureWindowsPath

import yaml
from yaml.events import AliasEvent, CollectionStartEvent, CollectionEndEvent, DocumentStartEvent

from sael.integration import security_confidentiality as security


def _limit(value, name):
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive configured limit")
    return value


def load_safe_yaml(data, *, max_bytes, max_depth):
    """Load a single JSON-compatible YAML document without tags, aliases or duplicate keys."""
    _limit(max_bytes, "max_bytes")
    _limit(max_depth, "max_depth")
    if not isinstance(data, bytes) or len(data) > max_bytes:
        raise ValueError("YAML input exceeds configured size or is not bytes")
    depth = documents = 0
    try:
        for event in yaml.parse(data, Loader=yaml.SafeLoader):
            if isinstance(event, AliasEvent) or getattr(event, "anchor", None) or getattr(event, "tag", None):
                raise ValueError("YAML aliases, anchors and explicit tags are forbidden")
            if isinstance(event, DocumentStartEvent):
                documents += 1
                if documents > 1:
                    raise ValueError("multiple YAML documents forbidden")
            if isinstance(event, CollectionStartEvent):
                depth += 1
                if depth > max_depth:
                    raise ValueError("YAML depth limit exceeded")
            elif isinstance(event, CollectionEndEvent):
                depth -= 1

        class Loader(yaml.SafeLoader):
            def construct_mapping(self, node, deep=False):
                result = {}
                for key, value in self.construct_pairs(node, deep=deep):
                    if not isinstance(key, str) or key in result:
                        raise ValueError("YAML keys must be unique strings")
                    result[key] = value
                return result

        obj = yaml.load(data, Loader=Loader)
    except yaml.YAMLError as exc:
        raise ValueError("invalid YAML") from exc

    def json_value(value):
        if value is None or type(value) in (str, bool, int):
            return True
        if type(value) is float:
            return math.isfinite(value)
        if type(value) is list:
            return all(json_value(item) for item in value)
        if type(value) is dict:
            return all(isinstance(key, str) and json_value(item) for key, item in value.items())
        return False

    if not json_value(obj):
        raise ValueError("YAML value is outside the JSON subset")
    return obj


def validate_archive(archive, destination, *, max_entries, max_bytes, max_ratio, max_depth):
    """Validate ZIP metadata and destinations before extraction. Returns member names only."""
    _limit(max_entries, "max_entries")
    _limit(max_bytes, "max_bytes")
    _limit(max_depth, "max_depth")
    if type(max_ratio) not in (int, float) or not math.isfinite(max_ratio) or max_ratio <= 0:
        raise ValueError("max_ratio must be a positive configured limit")
    entries = archive.infolist()
    if len(entries) > max_entries:
        raise ValueError("archive entry limit exceeded")
    seen, files, total = set(), set(), 0
    for entry in entries:
        name = entry.filename
        if entry.orig_filename != name or "\0" in entry.orig_filename:
            raise ValueError("invalid archive member name")
        security.check_archive_member(destination, name)
        parts = PureWindowsPath(name).parts
        if not parts or len(parts) > max_depth:
            raise ValueError("archive depth limit exceeded")
        key = tuple(part.casefold() for part in parts)
        if key in seen or any(key[:i] in files for i in range(1, len(key))):
            raise ValueError("duplicate or conflicting archive member")
        if not entry.is_dir() and any(old[:len(key)] == key for old in seen):
            raise ValueError("conflicting archive member")
        mode = stat.S_IFMT(entry.external_attr >> 16)
        if mode not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise ValueError("archive links and special files forbidden")
        if entry.flag_bits & 1:
            raise ValueError("encrypted archive members forbidden")
        total += entry.file_size
        if total > max_bytes or (entry.file_size and
                                 (not entry.compress_size or entry.file_size / entry.compress_size > max_ratio)):
            raise ValueError("archive expansion limit exceeded")
        seen.add(key)
        if not entry.is_dir():
            files.add(key)
    return [entry.filename for entry in entries]


def write_sidecar_checked(root, name, data, *, kind, allowed_kinds, expected_snapshot_id,
                          current_snapshot, target_digest):
    """Update an existing JSON sidecar through its verified handle.

    The caller must serialize project writes and supply a current_snapshot callable.
    No path is reopened for writing after validation.
    """
    parts = PureWindowsPath(name).parts
    if len(parts) < 2 or parts[0].casefold() != ".sael":
        raise ValueError("sidecar path required")
    if not isinstance(data, bytes) or not callable(current_snapshot):
        raise ValueError("bytes and snapshot provider required")
    # Reject unsafe paths before opening and reject unauthorized kinds before any write.
    if kind not in allowed_kinds:
        raise PermissionError("kind not allowed")
    with security.open_checked(root, name, writable=True) as handle:
        before = handle.read()
        try:
            original_record, replacement = json.loads(before), json.loads(data)
        except (ValueError, UnicodeError) as exc:
            raise ValueError("JSON sidecar required") from exc
        if not isinstance(original_record, dict) or not isinstance(replacement, dict) or \
                original_record.get("kind") != kind or replacement.get("kind") != kind:
            raise PermissionError("sidecar kind mismatch")
        status, reason = security.check_write(kind, allowed_kinds, expected_snapshot_id,
                                              current_snapshot(), target_digest,
                                              "sha256:" + hashlib.sha256(before).hexdigest())
        if status != "ok":
            raise PermissionError(f"{status}: {reason}")
        with security.open_checked(root, name) as verify:
            a, b = os.fstat(handle.fileno()), os.fstat(verify.fileno())
            if not os.path.samestat(a, b):
                raise PermissionError("target replaced")
        handle.seek(0)
        handle.write(data)
        handle.truncate()
        handle.flush()
    return security.digest_bytes(data)
