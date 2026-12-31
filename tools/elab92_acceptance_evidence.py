"""Save a new SYS-92-04 fixture record with independent oracle and replay command."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from sael.core.elaboration_acceptance_preview import compare_platform_records, make_record, save_record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--compare", nargs=2, type=Path, metavar=("WINDOWS", "LINUX"))
    args = parser.parse_args()
    if args.compare:
        records = [json.loads(path.read_text(encoding="utf-8")) for path in args.compare]
        status = compare_platform_records(*records)
        print(status)
        return 0 if status == "pass" else 1
    record = make_record()
    record.update(python=platform.python_version(), platform=platform.platform(), os=platform.system(),
                  baseSha=subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                                         capture_output=True, text=True).stdout.strip(),
                  command="python tools/elab92_acceptance_evidence.py --output " + str(args.output))
    save_record(args.output, record)
    print(record["verdict"])
    return 0 if record["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
