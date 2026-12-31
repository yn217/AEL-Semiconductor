"""Read-only EXT-139 candidate report. Run with python -m sael.analysis.interpretation_compare_view."""

import argparse
import html
import json
from pathlib import Path
import sys

from .interpretation_compare import compare_lanes


def compare_input(data):
    if not isinstance(data, dict) or not isinstance(data.get("plan"), dict):
        raise ValueError("plan must be an object")
    plan = data["plan"]
    keys = plan.get("targetKeys")
    if (not isinstance(plan.get("scopeDigest"), str) or not plan["scopeDigest"].strip()
            or not isinstance(keys, list) or any(not isinstance(k, str) or not k for k in keys)
            or len(set(keys)) != len(keys)):
        raise ValueError("plan requires a scopeDigest and unique targetKeys")
    for side in ("leftRecords", "rightRecords"):
        if not isinstance(data.get(side), list) or any(not isinstance(r, dict) for r in data[side]):
            raise ValueError(side + " must be a list of records")
    # A caller assertion is not an independent access audit.
    return compare_lanes(plan, data["leftRecords"], data["rightRecords"], independence_verified=False)


def _cell(value):
    text = html.escape(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False), quote=False)
    for char, entity in (("|", "&#124;"), ("`", "&#96;"), ("[", "&#91;"), ("]", "&#93;")):
        text = text.replace(char, entity)
    return text


def render_report(result):
    lines = ["# Independent interpretation comparison", "",
             "Draft candidates. Agreement does not establish correctness or approval.", "",
             "| Target | Relation | Left records and sources | Right records and sources |",
             "| --- | --- | --- | --- |"]
    by_key = {d["targetKey"]: d for d in result["diffs"]}
    for key, state in result["matrix"].items():
        diff = by_key.get(key, {})
        lines.append("| " + " | ".join(_cell(v) for v in (
            key, diff.get("relation", "unprocessed"),
            diff.get("leftEvidence", state["left"]), diff.get("rightEvidence", state["right"]))) + " |")
    lines += ["", "## Evidence differences", ""]
    for diff in result["diffs"]:
        lines.append("- " + _cell(dict(targetKey=diff["targetKey"], relation=diff["relation"],
            axes=diff.get("axisDifferences", []), bindings=diff.get("evidenceBindingDifferences", []),
            evidence=diff.get("evidenceComparison"), limitations=diff.get("limitations", []))))
    lines += ["", "## Unprocessed and unrecognized targets", "",
              "- Unprocessed: " + _cell(result["unprocessedTargets"]),
              "- Unrecognized: " + _cell(result["unknownTargets"]), "", "## Rejected records", "",
              "- Left: " + _cell(result["rejected"]["left"]),
              "- Right: " + _cell(result["rejected"]["right"])]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON containing plan, leftRecords and rightRecords")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
        result = compare_input(data)
        output = (json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
                  if args.format == "json" else render_report(result))
    except (OSError, ValueError, TypeError, KeyError) as error:
        print("Cannot compare input: " + str(error), file=sys.stderr)
        return 2
    print(output, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
