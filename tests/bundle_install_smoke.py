"""Build, install and start new and rebuilt bundles using a local wheelhouse."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(command, **kwargs):
    subprocess.run([str(part) for part in command], check=True, **kwargs)


def environment_python(parent):
    return parent / ".venv-sael" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path)
    parser.add_argument("output", type=Path, help="New directory for bundles and evidence")
    args = parser.parse_args()
    wheelhouse, output = args.wheelhouse.resolve(), args.output.resolve()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dirty = subprocess.run(["git", "diff", "--quiet", "HEAD", "--"], cwd=ROOT).returncode
    if dirty not in (0, 1):
        raise RuntimeError("Cannot inspect source revision")
    output.mkdir(parents=True, exist_ok=False)
    env = dict(os.environ, PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"])
    evidence = []
    for name in ("new", "existing"):
        parent = output / name
        parent.mkdir()
        bundle = parent / "bundle"
        if name == "new":
            builder, interpreter, wheels = ROOT / "release_bundle.py", sys.executable, wheelhouse
        else:
            previous = output / "new" / "bundle"
            builder, interpreter, wheels = previous / "release_bundle.py", environment_python(previous.parent), previous / "wheels"
        run([interpreter, "-E", "-s", "-B", builder, "build", wheels, bundle], env=env)
        run([sys.executable, "-E", "-s", "-B", bundle / "release_bundle.py", "verify", bundle], env=env)
        installer = (["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", bundle / "install.ps1"]
                     if os.name == "nt" else ["sh", bundle / "install.sh"])
        run(installer, env=env)
        python = environment_python(parent)
        run([python, "-E", "-s", "-m", "pip", "check"], env=env)
        run([sys.executable, "-B", ROOT / "tests/bundle_smoke.py", bundle, python], env=env)
        sbom = json.loads((bundle / "sbom.json").read_text(encoding="utf8"))
        diff = json.loads((bundle / "source-diff.json").read_text(encoding="utf8"))
        manifest = hashlib.sha256((bundle / "manifest.json").read_bytes()).hexdigest()
        evidence.append(dict(bundle=name, manifestSha256=manifest, packages=sbom["packages"], sourceDiff=diff))
    report = dict(sourceRevision=revision, trackedChanges=bool(dirty), python=sys.version,
                  platform=platform.platform(), bundles=evidence)
    (output / "evidence.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print("New and rebuilt bundle installation and startup OK")


if __name__ == "__main__":
    main()
