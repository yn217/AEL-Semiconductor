"""Explicit, reviewed refresh of a plain Artifact's source hash."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

import model_loader as loader
from sael.integration.security_confidentiality import open_checked
from project_write_lock import publication_lock
from source_index import Changed, cache_dir


def plan(model, artifact_id, reason):
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 1000:
        raise ValueError('a reason of at most 1000 characters is required')
    record = model.records.get(artifact_id, {})
    source = model.sources.get(artifact_id)
    if (record.get('kind') != 'Artifact' or not source or artifact_id not in model.stale
            or record.get('documentSource')):
        raise ValueError('select a stale, plain source Artifact')
    paths = [p for p, (_, obj) in model.inputs.items() if obj is record]
    if len(paths) != 1:
        raise ValueError('bundled or ambiguous Artifact cannot be refreshed')
    path = paths[0]
    updated = dict(record, revision=record['revision'] + 1, contentHash=source.hash)
    loader.validate(updated)
    data = dict(snapshotId=model.snapshot_id, artifactId=artifact_id, sidecar=path.relative_to(model.root).as_posix(),
                sidecarHash=model.manifest[path], oldHash=record['contentHash'],
                newHash=source.hash, oldRevision=record['revision'],
                newRevision=updated['revision'], reason=reason.strip())
    return dict(data, planDigest=loader.digest(data)), updated


def apply(model, artifact_id, reason, expected_digest):
    with publication_lock(model.root):
        current = loader.load(model.root, model.profile, previous=model, verify=True)
        if current.fatal:
            raise ValueError('project has fatal diagnostics')
        data, updated = plan(current, artifact_id, reason)
        if data['planDigest'] != expected_digest:
            raise Changed('plan changed; preview again')
        path = loader.safe_path(current.root, data['sidecar'])
        source = current.sources[artifact_id]
        raw = (json.dumps(updated, ensure_ascii=False, indent=2) + '\n').encode('utf8')
        with source.path.open('rb') as stream:
            source.check(stream)
            hasher = hashlib.sha256()
            while chunk := stream.read(1024 * 1024):
                hasher.update(chunk)
            digest = hasher.hexdigest()
            source.check(stream)
        with open_checked(current.root, data['sidecar']) as stream:
            sidecar = stream.read(loader.SIDECAR_LIMIT + 1)
        if (len(sidecar) > loader.SIDECAR_LIMIT or digest != data['newHash']
                or hashlib.sha256(sidecar).hexdigest() != data['sidecarHash']):
            raise Changed('source or sidecar changed; preview again')
        # Retain the previous metadata and decision before publishing.
        audit = cache_dir(current.root) / ('artifact-refresh-' + data['planDigest'] + '.json')
        with audit.open('x', encoding='utf8') as stream:
            json.dump(dict(plan=data, previous=current.records[artifact_id]), stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temp = Path(stream.name)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        return dict(data, applied=True, audit=str(audit))
