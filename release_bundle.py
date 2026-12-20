"""Build and verify a platform-specific offline SAEL distribution."""
import argparse
import ast
from email.parser import BytesParser
import hashlib
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
RUNTIME = ("api_read.py", "browse.py", "coverage_report.py", "evidence.py", "hierarchy.py", "matrix_index.py", "release_gate.py",
           "model_loader.py", "pattern_diff.py", "project_init.py", "providers.py", "resolver.py", "reviews.py", "review_export.py", "rtl_diff.py", "spec_diff.py", "spec_import.py",
           "sael.py", "semiconductor_model.py", "serve.py", "source_archive.py", "source_diff.py",
           "source_index.py", "source_preview.py", "static_assets.py", "sv_adapter.py", "task_router.py", "release_bundle.py")
MANIFEST = "manifest.json"


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            value.update(chunk)
    return value.hexdigest()


def wheel_info(path):
    with ZipFile(path) as wheel:
        metadata = [name for name in wheel.namelist() if name.endswith(".dist-info/METADATA")]
        if len(metadata) != 1:
            raise ValueError(f"Invalid wheel metadata: {path.name}")
        info = BytesParser().parsebytes(wheel.read(metadata[0]))
    return dict(name=info["Name"], version=info["Version"],
                license=info["License-Expression"] or info["License"] or "unspecified",
                file=path.name, sha256=digest(path))


def runtime_sources():
    """Resolve imports of local modules, including imports inside functions."""
    pending = list(RUNTIME)
    included = set()
    while pending:
        name = pending.pop()
        if name in included:
            continue
        path = ROOT / name
        if not path.is_file():
            raise ValueError(f"Missing runtime module: {name}")
        included.add(name)
        tree = ast.parse(path.read_text(encoding="utf8"), filename=name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                modules = [node.module or ""]
            else:
                continue
            for module in modules:
                candidate = module.split(".")[0] + ".py"
                if candidate not in included and (ROOT / candidate).is_file():
                    pending.append(candidate)
    return [ROOT / name for name in sorted(included)]


def source_files():
    yield from runtime_sources()
    yield ROOT / "README.md"
    yield ROOT / "requirements.txt"
    for folder in ("viewer", "schemas", "db", "api", "examples/sync_fifo", "docs"):
        for path in sorted((ROOT / folder).rglob("*")):
            parts = path.relative_to(ROOT).parts
            if (path.is_file() and not any(p in {"__pycache__", ".sael-cache", "node_modules"} for p in parts)
                    and not (folder == "docs" and "benchmarks" in parts)):
                if path.is_symlink():
                    raise ValueError(f"Symlink is not permitted: {path}")
                yield path


def build(wheelhouse, output):
    output = output.resolve()
    if any(output.is_relative_to(ROOT / folder) for folder in
           ("viewer", "schemas", "db", "api", "examples/sync_fifo", "docs")):
        raise ValueError("Output must be outside bundled source directories")
    if output.exists():
        raise ValueError("Output directory already exists")
    wheels = sorted(wheelhouse.glob("*.whl"))
    if not wheels:
        raise ValueError("Wheelhouse is empty")
    packages = [wheel_info(path) for path in wheels]
    names = [p["name"].lower().replace("_", "-") for p in packages]
    if len(set(names)) != len(names) or any(not p["name"] or not p["version"] for p in packages):
        raise ValueError("Wheelhouse must contain one version per package")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "bundle"
        stage.mkdir()
        for path in source_files():
            target = stage / path.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        (stage / "wheels").mkdir()
        for path in wheels:
            shutil.copyfile(path, stage / "wheels" / path.name)
        (stage / "requirements.lock").write_text("".join(
            f'{p["name"]}=={p["version"]} --hash=sha256:{p["sha256"]}\n'
            for p in sorted(packages, key=lambda p: p["name"].lower())), encoding="utf8")
        # Check dependency closure and wheel compatibility on the build host.
        check = subprocess.run([sys.executable, "-m", "pip", "install", "--dry-run",
            "--ignore-installed", "--no-index", "--find-links", str(stage / "wheels"),
            "--require-hashes", "-r", str(stage / "requirements.lock"),
            "-r", str(stage / "requirements.txt")], capture_output=True, text=True)
        if check.returncode:
            raise ValueError("Wheelhouse validation failed: " + check.stderr.strip())
        (stage / "sbom.json").write_text(json.dumps(dict(
            python=platform.python_version(), platform=platform.platform(),
            packages=packages), indent=2) + "\n", encoding="utf8")
        (stage / "install.ps1").write_text(
            '$ErrorActionPreference = "Stop"\n'
            '$envPath = Join-Path (Split-Path $PSScriptRoot -Parent) ".venv-sael"\n'
            'if (Test-Path -LiteralPath $envPath) { throw "Environment already exists: $envPath" }\n'
            'python "$PSScriptRoot/release_bundle.py" verify "$PSScriptRoot"\n'
            'if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n'
            'python -m venv "$envPath"\nif ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n'
            '& "$envPath/Scripts/python.exe" -m pip install --no-index --find-links "$PSScriptRoot/wheels" --require-hashes -r "$PSScriptRoot/requirements.lock"\n'
            'exit $LASTEXITCODE\n', encoding="utf8")
        (stage / "install.sh").write_text(
            '#!/bin/sh\nset -eu\nroot=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)\n'
            'envpath="$(dirname "$root")/.venv-sael"\n'
            '[ ! -e "$envpath" ] || { echo "Environment already exists: $envpath" >&2; exit 1; }\n'
            'python3 "$root/release_bundle.py" verify "$root"\n'
            'python3 -m venv "$envpath"\n'
            '"$envpath/bin/python" -m pip install --no-index --find-links "$root/wheels" --require-hashes -r "$root/requirements.lock"\n',
            encoding="utf8")
        files = {p.relative_to(stage).as_posix(): digest(p) for p in sorted(stage.rglob("*")) if p.is_file()}
        (stage / MANIFEST).write_text(json.dumps(files, indent=2) + "\n", encoding="utf8")
        stage.rename(output)


def verify(directory):
    directory = directory.resolve()
    files = json.loads((directory / MANIFEST).read_text(encoding="utf8"))
    actual = set()
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ValueError("Bundle contains a symlink")
        if path.is_file() and path != directory / MANIFEST:
            name = path.relative_to(directory).as_posix()
            actual.add(name)
            if name not in files or digest(path) != files[name]:
                raise ValueError(f"Unexpected or modified file: {name}")
    if actual != set(files):
        raise ValueError("Bundle files are missing")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("build")
    create.add_argument("wheelhouse", type=Path)
    create.add_argument("output", type=Path)
    check = commands.add_parser("verify")
    check.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "build":
            build(args.wheelhouse, args.output)
        else:
            verify(args.directory)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")
    print("OK")


if __name__ == "__main__":
    main()
