"""Validate the candidate schema and schema-only examples; not product tests."""
import json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker

root = Path(__file__).resolve().parents[2]
schema = json.loads((root / "contracts/schemas/combination-record-candidate.schema.json").read_text(encoding="utf-8"))
cases = json.loads((root / "tests/contracts/combination-schema-cases.json").read_text(encoding="utf-8"))["cases"]
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema, format_checker=FormatChecker())
failed = 0
for case in cases:
    errors = list(validator.iter_errors(case["record"]))
    ok = (not errors) == case["valid"]
    print(case["id"], "PASS" if ok else "FAIL")
    if not ok:
        failed += 1
        for error in errors:
            print(" ", error.json_path, error.message)
print(f"{len(cases)-failed}/{len(cases)} schema expectations met; semantic checks not executed")
raise SystemExit(1 if failed else 0)
