"""Local GUI gate review and non-destructive rollback preparation (GUI-029/030)."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import subprocess
import tempfile
import time
import uuid

from sael.core import gui_acceptance_gate as gate, gui_migration_ledger as migration
from sael.integration.security_confidentiality import check_relative_path, open_checked


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf8')).hexdigest()


def binding(context):
    keys = ('projectId', 'snapshotId', 'profileId')
    if not isinstance(context, dict) or any(not isinstance(context.get(k), str) or not context[k] for k in keys):
        raise ValueError('project, snapshot and profile required')
    return {k: context[k] for k in keys}


def db_open(root):
    name = '.sael/coverage/gui-release.sqlite3'
    path = check_relative_path(root, name)
    for suffix in ('-wal', '-shm', '-journal'):
        check_relative_path(root, name + suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, isolation_level=None, timeout=30)
    db.execute('CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY, binding TEXT, body TEXT, actor TEXT, reason TEXT, at REAL)')
    return db


def db_read(root):
    name = '.sael/coverage/gui-release.sqlite3'
    path = check_relative_path(root, name)
    for suffix in ('-wal', '-shm', '-journal'):
        check_relative_path(root, name + suffix)
    return sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) if path.is_file() else None


def load_manifest(root, name):
    if not isinstance(name, str) or not name.lower().endswith('.json'):
        raise ValueError('local JSON manifest required')
    with open_checked(root, name) as f:
        raw = f.read(16 * 1024 * 1024 + 1)
    if len(raw) > 16 * 1024 * 1024:
        raise ValueError('manifest exceeds size limit')
    value = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(value, dict):
        raise ValueError('manifest must be an object')
    return value, hashlib.sha256(raw).hexdigest()


def usability_report(root, name):
    """Return aggregates only; never return participant rows or raw events."""
    from sael.core.usability_observations import analyze
    from sael.source.model_loader import unique
    if not isinstance(name, str) or not name.lower().endswith('.json'):
        raise ValueError('local JSON study required')
    with open_checked(root, name) as stream:
        raw = stream.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError('study exceeds 8 MiB')
    study = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique)
    if not isinstance(study, dict) or len(study.get('assignments', [])) > 2000:
        raise ValueError('study exceeds interactive analysis limit')
    return dict(report=analyze(study), sourceDigest=hashlib.sha256(raw).hexdigest(), approved=False)


def implementation_identity(root=None):
    """Identify the running source build when a Git checkout is available."""
    root = Path(root) if root is not None else Path(__file__).resolve().parents[3]
    if not (root / '.git').exists():
        return dict(commitSha=None, clean=None)
    try:
        def git(*args):
            return subprocess.run(['git', '-C', str(root), *args], capture_output=True,
                                  text=True, timeout=5, check=True).stdout.strip()
        commit = git('rev-parse', 'HEAD')
        changes = git('status', '--porcelain', '--untracked-files=normal', '--',
                      'src/sael', 'viewer', 'contracts', 'compat', 'schemas', 'api', 'db',
                      'pyproject.toml', 'setup.py', 'sael.py', 'serve.py', 'tools/launchers')
        return dict(commitSha=commit, clean=not bool(changes))
    except (OSError, subprocess.SubprocessError):
        return dict(commitSha=None, clean=None)


def evaluate(root, context, name):
    data, source_digest = load_manifest(root, name)
    scope = binding(context)
    if any(data.get(k) != v for k, v in scope.items()):
        raise ValueError('manifest scope mismatch')
    obligations, runs = data.get('obligations'), data.get('runs')
    if not isinstance(obligations, list) or not isinstance(runs, list):
        raise ValueError('obligations and runs required')
    problems = []
    for o in obligations:
        problems.extend(gate.validate_obligation(o))
    for r in runs:
        problems.extend(gate.validate_manifest(r))
    if problems:
        return dict(status='BLOCKED', problems=problems, manifestDigest=source_digest)
    if not data.get('guiGatePolicy') or not data.get('guiGateBaseline'):
        raise ValueError('GUI gate policy and baseline required')
    baseline = data['guiGateBaseline']
    if not data.get('commitSha') or baseline.get('commitSha') != data['commitSha']:
        raise ValueError('baseline commit mismatch')
    gates = gate.evaluate_gui_gates(obligations, runs, data.get('approvals', []), data['guiGatePolicy'],
        baseline, data.get('humanGateReviews', []), provisional=data.get('provisional', True),
        evidence_root=root, test_inventory=data.get('testInventoryComparison'))
    migration_summary = None
    if 'migration' in data:
        migration_summary = migration.summarize(data['migration'], data.get('legacyUniverse'))
        if 'mappingGroups' not in data or 'behaviorInventories' not in data:
            migration_summary['complete'] = False
        else:
            migration.validate_mapping_groups(data['migration'], data['mappingGroups'])
            inv = data['behaviorInventories']
            migration_summary['behavior'] = migration.compare_behavior_contracts(
                inv['before'], inv['after'], data['migration'], data.get('legacyUniverse'))
            migration_summary['complete'] &= migration_summary['behavior']['complete']
        migration_summary['evidence'] = migration.evaluate_migration_evidence(
            data.get('dataPreview'), data.get('rollbackPlans'))
        migration_summary['complete'] &= migration_summary['evidence']['status'] == 'REQUIRES_EVIDENCE_REVIEW'
        from datetime import datetime, timezone
        migration_summary['flags'] = migration.evaluate_flag_rollout(
            data.get('featureFlags'), datetime.now(timezone.utc), data.get('flagsNotRequiredReason'))
        migration_summary['complete'] &= migration_summary['flags']['status'] == 'REQUIRES_EVIDENCE_REVIEW'
        if migration_summary['evidence']['status'] == 'REQUIRES_EVIDENCE_REVIEW':
            backups = verify_migration_backups(root, context, data['rollbackPlans'])
            migration_summary['evidence']['backups'] = backups
            migration_summary['complete'] &= all(item['verified'] for item in backups)
    gates.pop('evidenceReport', None)  # Never return evidence contents.
    build = implementation_identity()
    build_matches = build['clean'] is True and build['commitSha'] == data['commitSha']
    return dict(status='REQUIRES_INDEPENDENT_REVIEW' if gates['status'] == 'PASS' and
                migration_summary and migration_summary['complete'] and build_matches else 'BLOCKED',
                manifestDigest=source_digest, baseline=baseline, gates=gates, migration=migration_summary,
                implementation=build, problems=[] if build_matches else ['running build is unavailable, dirty, or differs from baseline'],
                canonicalChanged=False)


def db_name(name):
    if not isinstance(name, str):
        raise ValueError('database path required')
    p = PurePosixPath(name.replace('\\', '/'))
    if len(p.parts) != 3 or p.parts[:2] != ('.sael', 'coverage') or p.suffix != '.sqlite3':
        raise ValueError('only coverage databases may be backed up')
    return p.as_posix()


def stream_digest(stream):
    h = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
        h.update(chunk)
    return h.hexdigest()


def file_digest(root, name):
    with open_checked(root, name) as stream:
        return stream_digest(stream)


def local_digest(path):
    with path.open('rb') as stream:
        return stream_digest(stream)


def backup_sources(root, names):
    if not isinstance(names, list) or not 1 <= len(names) <= 64:
        raise ValueError('select 1 to 64 coverage databases')
    names = [db_name(n) for n in names]
    if len(set(names)) != len(names):
        raise ValueError('duplicate database')
    result = {}
    for name in sorted(names):
        result[name] = {'main': file_digest(root, name)}
        wal = check_relative_path(root, name + '-wal')
        result[name]['wal'] = file_digest(root, name + '-wal') if wal.is_file() else None
    return result


def backup_preview(root, context, names):
    sources = backup_sources(root, names)
    body = dict(binding=binding(context), sources=sources, operation='BACKUP')
    return dict(previewDigest=digest(body), sources=sources, canonicalChanged=False)


def create_backup(root, context, names, expected):
    preview = backup_preview(root, context, names)
    if expected != preview['previewDigest']:
        raise ValueError('backup preview changed')
    base = check_relative_path(root, '.sael-workbench/gui-release-backups')
    base.mkdir(parents=True, exist_ok=True)
    ident = str(uuid.uuid4())
    with tempfile.TemporaryDirectory(dir=base) as temp:
        stage = Path(temp) / 'backup'
        stage.mkdir()
        files = {}
        for i, name in enumerate(preview['sources']):
            source = check_relative_path(root, name)
            target = stage / (str(i) + '.sqlite3')
            src = sqlite3.connect(source.as_uri() + '?mode=ro', uri=True, timeout=30)
            dst = sqlite3.connect(target)
            try:
                src.backup(dst)
                if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('backup integrity check failed')
            finally:
                dst.close()
                src.close()
            files[name] = dict(file=target.name, sha256=local_digest(target))
        if backup_sources(root, names) != preview['sources']:
            raise ValueError('source changed during backup; retry preview')
        manifest = dict(binding=binding(context), sources=preview['sources'], files=files, id=ident)
        (stage / 'manifest.json').write_text(canonical(manifest), encoding='utf8')
        stage.rename(base / ident)
    return dict(backupId=ident, databases=len(files), canonicalChanged=False)


def stage_restore(root, context, ident, expected=None, commit=False):
    if not isinstance(ident, str) or str(uuid.UUID(ident)) != ident:
        raise ValueError('invalid backup ID')
    base = '.sael-workbench/gui-release-backups/' + ident
    manifest, manifest_hash = load_manifest(root, base + '/manifest.json')
    if manifest.get('binding') != binding(context) or manifest.get('id') != ident:
        raise ValueError('backup scope mismatch')
    files = manifest.get('files')
    if not isinstance(files, dict) or not files or set(files) != set(manifest.get('sources', {})):
        raise ValueError('invalid backup manifest')
    for name, entry in files.items():
        db_name(name)
        filename = entry.get('file')
        if not isinstance(filename, str) or not filename.removesuffix('.sqlite3').isdigit() or not filename.endswith('.sqlite3'):
            raise ValueError('invalid backup file')
        if file_digest(root, base + '/' + filename) != entry.get('sha256'):
            raise ValueError('backup digest mismatch')
    token = digest([binding(context), ident, manifest_hash, 'STAGE_RESTORE'])
    if not commit:
        return dict(previewDigest=token, databases=sorted(files), canonicalChanged=False)
    if token != expected:
        raise ValueError('restore preview changed')
    destination = check_relative_path(root, '.sael-workbench/gui-release-restores')
    destination.mkdir(parents=True, exist_ok=True)
    restore_id = str(uuid.uuid4())
    with tempfile.TemporaryDirectory(dir=destination) as temp:
        stage = Path(temp) / 'restore'
        stage.mkdir()
        restored = {}
        for name, entry in files.items():
            target = stage / Path(name).name
            with open_checked(root, base + '/' + entry['file']) as src, target.open('xb') as dst:
                shutil.copyfileobj(src, dst)
            if local_digest(target) != entry['sha256']:
                raise ValueError('backup changed during staging')
            db = sqlite3.connect(target.resolve().as_uri() + '?mode=ro', uri=True)
            try:
                if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('restored database integrity check failed')
            finally:
                db.close()
            restored[name] = entry['sha256']
        receipt = dict(id=restore_id, binding=binding(context), backupId=ident,
                       backupPreviewDigest=token, files=restored, integrityCheck='ok', canonicalChanged=False)
        (stage / 'receipt.json').write_text(canonical(receipt), encoding='utf8')
        stage.rename(destination / restore_id)
    return dict(restoreId=restore_id, restoreDigest=digest(receipt), databases=sorted(files), canonicalChanged=False)


def verify_migration_backups(root, context, plans):
    """Verify backup and isolated restore receipts without changing canonical data."""
    results = []
    covered = set()
    for index, plan in enumerate(plans):
        if 'schema-data' not in plan['layers']:
            continue
        changed_sources = []
        try:
            preview = stage_restore(root, context, plan.get('backupId'))
            verified = preview['previewDigest'] == plan.get('backupDigest')
            restore_id = plan.get('restoreId')
            if not isinstance(restore_id, str) or str(uuid.UUID(restore_id)) != restore_id:
                raise ValueError('invalid restore ID')
            base = '.sael-workbench/gui-release-restores/' + restore_id
            receipt, _ = load_manifest(root, base + '/receipt.json')
            if (receipt.get('id') != restore_id or receipt.get('binding') != binding(context)
                    or receipt.get('backupId') != plan['backupId']
                    or receipt.get('backupPreviewDigest') != preview['previewDigest']
                    or receipt.get('integrityCheck') != 'ok'
                    or receipt.get('canonicalChanged') is not False
                    or digest(receipt) != plan.get('restoreTestDigest')):
                raise ValueError('restore receipt mismatch')
            files = receipt.get('files')
            if not isinstance(files, dict) or set(files) != set(preview['databases']):
                raise ValueError('restore inventory mismatch')
            for name, expected in files.items():
                db_name(name)
                if file_digest(root, base + '/' + PurePosixPath(name).name) != expected:
                    raise ValueError('restored file digest mismatch')
            # Match receipt hashes to the original backup, not only to the receipt.
            backup, _ = load_manifest(root, '.sael-workbench/gui-release-backups/' + plan['backupId'] + '/manifest.json')
            verified &= all(files[name] == backup['files'][name]['sha256'] for name in files)
            # A valid restore of an older backup cannot preserve writes made
            # since that backup. Require a fresh backup and restore rehearsal.
            current = backup_sources(root, sorted(files))
            changed_sources = [name for name in sorted(files) if current[name] != backup['sources'].get(name)]
            verified &= not changed_sources
            if verified:
                covered.update(files)
        except (ValueError, OSError, TypeError, KeyError):
            verified = False
        results.append(dict(planIndex=index, verified=verified, changedSources=changed_sources))
    # A valid subset of backups cannot prove preservation of the other review,
    # draft and receipt stores. Include the release report store itself.
    directory = check_relative_path(root, '.sael/coverage')
    required = {'.sael/coverage/' + path.name for path in directory.glob('*.sqlite3') if path.is_file()}
    missing = sorted(required - covered)
    for result in results:
        result['missingSources'] = missing
        result['verified'] &= not missing
    return results


def action(root, context, operation, payload=None, actor='', reason=''):
    scope = binding(context)
    p = payload or {}
    if operation == 'history':
        db = db_read(root)
        if db is None:
            return dict(reports=[])
        try:
            return dict(reports=[dict(id=i, actor=a, reason=r, at=t) for i,a,r,t in db.execute(
                'SELECT id,actor,reason,at FROM reports WHERE binding=? ORDER BY at DESC LIMIT 100', (canonical(scope),))])
        finally:
            db.close()
    if operation == 'report':
        ident = p.get('reportId')
        if not isinstance(ident, str) or len(ident) != 64:
            raise ValueError('invalid report ID')
        db = db_read(root)
        if db is None:
            raise ValueError('report unavailable')
        try:
            row = db.execute('SELECT body FROM reports WHERE id=? AND binding=?',
                             (ident, canonical(scope))).fetchone()
            if not row:
                raise ValueError('report unavailable')
            return json.loads(row[0])
        finally:
            db.close()
    if operation == 'usability-report':
        return usability_report(root, p.get('studyPath'))
    if operation == 'switch-preview':
        from datetime import datetime, timezone
        manifest, source_digest = load_manifest(root, p.get('manifestPath'))
        if any(manifest.get(k) != v for k, v in scope.items()):
            raise ValueError('manifest scope mismatch')
        transition = manifest.get('flagTransition')
        if not isinstance(transition, dict):
            raise ValueError('flag transition required')
        workspace = transition.get('workspace')
        if not isinstance(workspace, dict) or any(workspace.get(k) != v for k, v in scope.items()):
            raise ValueError('workspace scope mismatch')
        result = migration.preview_flag_transition(manifest.get('featureFlags'), transition.get('enabled'),
            transition.get('desired'), transition.get('audience'), workspace, datetime.now(timezone.utc))
        return dict(result=result, sourceDigest=source_digest, applied=False)
    if operation == 'acceptance-candidates':
        from sael.core.gui_acceptance_candidates import inventory
        return inventory()
    if not isinstance(actor, str) or not actor.strip() or not isinstance(reason, str) or not reason.strip():
        raise ValueError('actor and reason required')
    if operation in ('gate-preview', 'gate-save'):
        result = evaluate(root, context, p.get('manifestPath'))
        token = digest([scope, p.get('manifestPath'), result, actor, reason, 'GATE'])
        if operation == 'gate-preview':
            return dict(result=result, previewDigest=token)
        if p.get('previewDigest') != token:
            raise ValueError('gate preview changed')
        ident = digest([scope, result, actor, reason])
        db = db_open(root)
        try:
            db.execute('INSERT OR IGNORE INTO reports VALUES (?,?,?,?,?,?)',
                       (ident, canonical(scope), canonical(result), actor, reason, time.time()))
        finally:
            db.close()
        return dict(reportId=ident, status=result['status'], canonicalChanged=False)
    if operation == 'backup-preview':
        return backup_preview(root, context, p.get('paths'))
    if operation == 'backup-create':
        return create_backup(root, context, p.get('paths'), p.get('previewDigest'))
    if operation in ('restore-preview', 'restore-stage'):
        return stage_restore(root, context, p.get('backupId'), p.get('previewDigest'), operation == 'restore-stage')
    raise ValueError('unknown GUI release operation')
