"""Build and verify a platform-specific offline SAEL distribution."""

from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sael.project.resources import RESOURCE_ROOT
import argparse
import ast
from email.parser import BytesParser
import hashlib
import json
import platform
import shutil
import subprocess
import tempfile
from zipfile import ZipFile

ROOT = RESOURCE_ROOT
RUNTIME = ("api_read.py", "browse.py", "coverage_report.py", "evidence.py", "hierarchy.py", "matrix_index.py", "release_gate.py",
           "model_loader.py", "pattern_diff.py", "project_init.py", "providers.py", "resolver.py", "reviews.py", "review_export.py", "rtl_diff.py", "spec_diff.py", "spec_import.py",
           "sael.py", "semiconductor_model.py", "serve.py", "source_archive.py", "source_diff.py",
           "source_index.py", "source_preview.py", "static_assets.py", "sv_adapter.py", "task_router.py", "release_bundle.py")
MANIFEST = "manifest.json"
DIFF = "source-diff.json"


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
    def locate(name):
        if (ROOT / name).is_file():
            return name
        if (ROOT / "compat" / "python" / name).is_file():
            return "compat/python/" + name
        return name

    pending = [locate(name) for name in RUNTIME]
    pending += [p.relative_to(ROOT).as_posix() for p in (ROOT / "src" / "sael").rglob("*.py")]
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
                candidate = locate(module.split(".")[0] + ".py")
                if candidate not in included and (ROOT / candidate).is_file():
                    pending.append(candidate)
    return [ROOT / name for name in sorted(included)]


def bundled_paths():
    """Use the Git index or an existing distribution's verified file list."""
    if (ROOT / ".git").exists():
        result = subprocess.run(["git", "ls-files", "--cached", "-z"], cwd=ROOT, capture_output=True)
        if result.returncode:
            raise ValueError("Cannot read Git bundle file list")
        names = result.stdout.decode("utf8").split("\0")
    elif (ROOT / MANIFEST).is_file():
        verify(ROOT)
        names = json.loads((ROOT / MANIFEST).read_text(encoding="utf8")).keys()
    else:
        raise ValueError("Build requires a Git checkout or a verified distribution manifest")
    paths = set()
    for name in names:
        if not name:
            continue
        relative = Path(name)
        if relative.anchor or ".." in relative.parts:
            raise ValueError(f"Invalid bundle path: {name}")
        paths.add(relative)
    return paths


def source_files():
    allowed = bundled_paths()
    required = {path.relative_to(ROOT) for path in runtime_sources()} | {
        Path("README.md"), Path("requirements.txt")}
    if not required <= allowed:
        raise ValueError("Runtime files must be included in the bundle file list")
    folders = tuple(Path(p) for p in ("viewer", "contracts", "examples/sync_fifo", "docs"))
    selected = required | {p for p in allowed if any(p.is_relative_to(folder) for folder in folders)
                           and not any(part in {"__pycache__", ".sael-cache", "node_modules"} for part in p.parts)
                           and not (p.is_relative_to(Path("docs")) and "benchmarks" in p.parts)}
    for relative in sorted(selected):
        path = ROOT / relative
        if any(parent.is_symlink() for parent in (path, *path.parents) if parent != ROOT and parent.is_relative_to(ROOT)):
            raise ValueError(f"Symlink is not permitted: {relative}")
        if not path.is_file():
            raise ValueError(f"Bundle file missing: {relative}")
        yield path


def source_diff(stage):
    """Compare the staged distribution with the files tracked in the source tree."""
    original = {}
    for relative in bundled_paths():
        name = relative.as_posix()
        if name not in (MANIFEST, DIFF) and (ROOT / relative).is_file():
            original[name] = digest(ROOT / relative)
    bundle = {p.relative_to(stage).as_posix(): digest(p) for p in sorted(stage.rglob("*"))
              if p.is_file() and p.relative_to(stage).as_posix() not in (MANIFEST, DIFF)}
    return dict(added=sorted(set(bundle) - set(original)),
                removed=sorted(set(original) - set(bundle)),
                modified=sorted(n for n in set(bundle) & set(original) if bundle[n] != original[n]))


def build(wheelhouse, output):
    output = output.resolve()
    if any(output.is_relative_to(ROOT / folder) for folder in
           ("viewer", "contracts", "examples/sync_fifo", "docs")):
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
            'python -B "$PSScriptRoot/src/sael/core/release_bundle.py" verify "$PSScriptRoot"\n'
            'if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n'
            'python -m venv "$envPath"\nif ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n'
            '& "$envPath/Scripts/python.exe" -m pip install --no-index --find-links "$PSScriptRoot/wheels" --require-hashes -r "$PSScriptRoot/requirements.lock"\n'
            'exit $LASTEXITCODE\n', encoding="utf8")
        (stage / "install.sh").write_text(
            '#!/bin/sh\nset -eu\nroot=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)\n'
            'envpath="$(dirname "$root")/.venv-sael"\n'
            '[ ! -e "$envpath" ] || { echo "Environment already exists: $envpath" >&2; exit 1; }\n'
            'python3 -B "$root/src/sael/core/release_bundle.py" verify "$root"\n'
            'python3 -m venv "$envpath"\n'
            '"$envpath/bin/python" -m pip install --no-index --find-links "$root/wheels" --require-hashes -r "$root/requirements.lock"\n',
            encoding="utf8")
        (stage / DIFF).write_text(json.dumps(source_diff(stage), indent=2) + "\n", encoding="utf8")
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
