"""Persist an explicitly supplied human release action against a fresh assessment.

The caller must obtain the human action through its trusted review workflow.
This service never manufactures a reviewer or promotes a Core decision.
"""
import json
import os
from pathlib import Path
import tempfile

from . import product_integration as decisions
from . import product_release_workflow as workflow
from .release_gate import scope_digest
import model_loader


def record_review(model, manifest_name, history_name, outcome, reviewer_record, decided_at, *, risk_refs=decisions._UNSET):
    """Append a verified action to a separate project-relative JSONL history.

    The same exclusive lock name is used by the Core assessment workflow.
    A changed manifest, stale action or invalid history leaves the file intact.
    """
    root = model.root.resolve()
    manifest = model_loader.safe_path(root, str(manifest_name))
    history = model_loader.safe_path(root, str(history_name))
    data = workflow._read_json(manifest)
    if not isinstance(data, dict) or not isinstance(data.get('scope'), dict):
        raise ValueError('Invalid release manifest')
    registered = {Path(p).resolve() for p in getattr(model, 'paths', {}).values()}
    artifacts = {(manifest.parent / item['artifact']).resolve() for item in data.get('evidence', [])
                 if isinstance(item, dict) and isinstance(item.get('artifact'), str)}
    if history == manifest or history.resolve() in registered | artifacts or history.suffix != '.jsonl':
        raise ValueError('History must be a separate .jsonl file outside registered sources')
    if not history.parent.is_dir():
        raise ValueError('History parent directory must already exist')
    lock = history.with_name(history.name + '.lock')
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        os.close(fd)
        rows = workflow._read_history(history)
        decisions.current(rows)
        assessment = workflow.assess(model, manifest_name)
        if workflow._read_json(manifest) != data:
            raise ValueError('Release manifest changed during review')
        if assessment['decision']['scopeDigest'] != scope_digest(data['scope']):
            raise ValueError('Release scope changed during review')
        updated = decisions.record_human_decision(rows, data['scope'], assessment['gate'], outcome,
                                                   reviewer_record, decided_at, risk_refs)
        previous = history.read_bytes() if history.exists() else b''
        if previous and not previous.endswith(b'\n'):
            raise ValueError('Incomplete history tail')
        addition = ''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in updated[len(rows):])
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile(dir=history.parent, prefix='.release-', delete=False) as stream:
                temp_name = stream.name
                stream.write(previous + addition.encode('utf8'))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, history)
            temp_name = None
        finally:
            if temp_name is not None:
                Path(temp_name).unlink(missing_ok=True)
        return updated
    finally:
        lock.unlink()
