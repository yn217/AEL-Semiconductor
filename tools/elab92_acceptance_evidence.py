"""Save a new SYS-92-04 fixture record with independent oracle and replay command."""
import argparse
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from sael.core.elaboration_acceptance_preview import make_record, save_record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    record = make_record()
    record.update(python=platform.python_version(), platform=platform.platform(),
                  baseSha=subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                                         capture_output=True, text=True).stdout.strip(),
                  command="python tools/elab92_acceptance_evidence.py --output " + str(args.output))
    save_record(args.output, record)
    print(record["verdict"])
    return 0 if record["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
