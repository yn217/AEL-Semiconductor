"""Analyze a local GUI-028 study file. No upload or raw-event output."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sael.core.usability_observations import analyze


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", help="UTF-8 JSON study file, or - for stdin")
    args = parser.parse_args()
    try:
        text = sys.stdin.read() if args.study == "-" else Path(args.study).read_text(encoding="utf-8-sig")
        result = analyze(json.loads(text))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        # Avoid echoing input values or file paths in error output.
        print("Study input could not be validated (" + type(exc).__name__ + ").", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
