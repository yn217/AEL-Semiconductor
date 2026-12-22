"""Project backup and restore with manifest verification (docs/98 §8)."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from datetime import datetime, timezone

MANIFEST = "backup-manifest.json"
FORMAT_VERSION = 1
EXCLUDED_PARTS = {".git", ".sael-cache", "__pycache__", "node_modules"}
SECRET_NAMES = {".env", "provider-config.json", "credentials.json"}
SECRET_SUFFIXES = (".pem", ".key", ".pfx")


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            value.update(chunk)
    return value.hexdigest()


def classify(relative):
    """Return the file kind, or None when excluded by default."""
    if EXCLUDED_PARTS & set(relative.parts):
        return None
    if relative.name.lower() in SECRET_NAMES or relative.suffix.lower() in SECRET_SUFFIXES:
        return None
    if relative.parts[0] == ".sael":
        return "review" if "reviews" in relative.parts else "sidecar"
    if relative.parts[0] == "evidence":
        return "evidence"
    if relative.suffix.lower() in {".json", ".yaml", ".yml", ".toml"} and len(relative.parts) == 1:
        return "config"
    return "source"


def _safe_relative(name):
    relative = Path(name)
    if not name or relative.is_absolute() or relative.anchor or ".." in relative.parts:
        raise ValueError(f"Invalid backup path: {name}")
    return relative


def create(project, output, project_id="project"):
    project, output = project.resolve(), output.resolve()
    if not project.is_dir():
        raise ValueError("Project directory not found")
    if output.exists():
        raise ValueError("Backup directory already exists")
    if output.is_relative_to(project) or project.is_relative_to(output):
        raise ValueError("Backup must be outside the project")
    entries, excluded = [], []
    for path in sorted(project.rglob("*")):
        relative = path.relative_to(project)
        if path.is_symlink():
            raise ValueError(f"Symlink is not permitted: {relative.as_posix()}")
        if not path.is_file():
            continue
        kind = classify(relative)
        if kind is None:
            excluded.append(relative.as_posix())
            continue
        entries.append((path, relative, kind))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".backup-staging-") as temp:
        stage = Path(temp) / "backup"
        files = []
        for path, relative, kind in entries:
            before = digest(path)
            target = stage / "files" / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            if digest(path) != before or digest(target) != before:
                raise ValueError(f"Input changed during backup: {relative.as_posix()}")
            files.append(dict(relativePath=relative.as_posix(), kind=kind,
                              byteLength=target.stat().st_size, sha256=before, required=True))
        scope = hashlib.sha256(json.dumps([[f["relativePath"], f["sha256"]] for f in files]).encode()).hexdigest()
        manifest = dict(backupId=scope[:16], formatVersion=FORMAT_VERSION, projectId=project_id,
                        createdAt=datetime.now(timezone.utc).isoformat(), files=files,
                        excludedRefs=excluded, scopeDigest=scope)
        (stage / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf8")
        verify(stage)
        stage.rename(output)
    return manifest


def verify(backup):
    """Return the manifest, or raise when the backup is incomplete or altered."""
    backup = backup.resolve()
    manifest_path = backup / MANIFEST
    if not manifest_path.is_file():
        raise ValueError("Backup manifest is missing (incomplete backup)")
    manifest = json.loads(manifest_path.read_text(encoding="utf8"))
    if manifest.get("formatVersion") != FORMAT_VERSION:
        raise ValueError("Unsupported backup format version")
    listed = set()
    for item in manifest["files"]:
        relative = _safe_relative(item["relativePath"])
        path = backup / "files" / relative
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Backup file missing: {item['relativePath']}")
        if path.stat().st_size != item["byteLength"] or digest(path) != item["sha256"]:
            raise ValueError(f"Backup file corrupted: {item['relativePath']}")
        listed.add(relative)
    for path in (backup / "files").rglob("*"):
        if path.is_symlink() or (path.is_file() and path.relative_to(backup / "files") not in listed):
            raise ValueError(f"Unexpected backup file: {path.relative_to(backup / 'files').as_posix()}")
    return manifest


def restore(backup, target, replace=False):
    """Restore into a staging area, verify, then activate; keep the old project on failure."""
    backup, target = backup.resolve(), target.resolve()
    report = dict(backupRef=str(backup), targetRoot=str(target), preflightStatus="failed",
                  activationState="not-activated", missingFiles=[], invalidFiles=[])
    try:
        manifest = verify(backup)
    except ValueError as exc:
        report["invalidFiles"].append(str(exc))
        return report
    report["preflightStatus"] = "passed"
    if target.exists() and not replace:
        report["invalidFiles"].append("Target exists; explicit replace approval required")
        report["preflightStatus"] = "failed"
        return report
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(dir=target.parent, prefix=".restore-staging-"))
    old = None
    try:
        shutil.copytree(backup / "files", stage, dirs_exist_ok=True)
        for item in manifest["files"]:
            if digest(stage / item["relativePath"]) != item["sha256"]:
                raise ValueError(f"Restored file mismatch: {item['relativePath']}")
        if target.exists():
            old = target.with_name(target.name + ".previous")
            if old.exists():
                raise ValueError("Previous generation already exists: " + old.name)
            os.replace(target, old)
        os.replace(stage, target)
        report["activationState"] = "activated"
    except (OSError, ValueError) as exc:
        report["invalidFiles"].append(str(exc))
        shutil.rmtree(stage, ignore_errors=True)
        if old is not None and not target.exists():
            os.replace(old, target)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("create")
    make.add_argument("project", type=Path)
    make.add_argument("output", type=Path)
    check = commands.add_parser("verify")
    check.add_argument("backup", type=Path)
    back = commands.add_parser("restore")
    back.add_argument("backup", type=Path)
    back.add_argument("target", type=Path)
    back.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "create":
            create(args.project, args.output)
        elif args.command == "verify":
            verify(args.backup)
        else:
            report = restore(args.backup, args.target, args.replace)
            print(json.dumps(report, indent=2))
            if report["activationState"] != "activated":
                sys.exit(1)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")
    print("OK")


if __name__ == "__main__":
    main()
