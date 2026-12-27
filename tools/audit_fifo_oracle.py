"""Compare the fixed FIFO oracle with the specification's acceptance table.

This is a specification consistency check. It does not certify human review
or use RTL, simulation output, or the product condition evaluator.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "examples/sync_fifo/specs/fifo.md"
ORACLE = ROOT / "tests/contracts/fifo-decision-oracle.json"


def audit(spec, oracle, depth=8):
    section = spec.split("### REQ-FIFO-007", 1)[1].split("<!-- REQ-", 1)[0]
    rules = {}
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 6 or cells[1] not in ("0", "1"):
            continue
        category, wr, rd, wa, ra, post = cells
        if category not in ("0", "1..DEPTH-1", "DEPTH"):
            raise ValueError("Unknown occupancy category: " + category)
        key = category, int(wr), int(rd)
        if key in rules or wa not in ("0", "1") or ra not in ("0", "1"):
            raise ValueError("Invalid or duplicate specification row")
        rules[key] = int(wa), int(ra), post
    if len(rules) != 12:
        raise ValueError("Expected 12 specification rows")
    expected_inputs = {(rst, occ, wr, rd) for rst in (0, 1) for occ in (0, depth // 2, depth)
                       for wr in (0, 1) for rd in (0, 1)}
    seen, errors = set(), []
    for row in oracle["rows"]:
        i = row["input"]
        key = tuple(i[k] for k in ("rst_n", "pre_occupancy", "wr_en", "rd_en"))
        if any(type(value) is not int for value in key) or key not in expected_inputs or key in seen:
            errors.append(dict(row=row["id"], reason="invalid or duplicate input"))
            continue
        seen.add(key)
        rst, occ, wr, rd = key
        if not rst:
            wa, ra, post = 0, 0, 0
        else:
            category = "0" if occ == 0 else "DEPTH" if occ == depth else "1..DEPTH-1"
            wa, ra, expr = rules[category, wr, rd]
            values = {"0": 0, "1": 1, "DEPTH": depth, "DEPTH-1": depth - 1,
                      "unchanged": occ, "pre-1": occ - 1, "pre+1": occ + 1}
            if expr not in values:
                raise ValueError("Unknown post expression: " + expr)
            post = values[expr]
        expected = dict(wr_accept=wa, rd_accept=ra, post_occupancy=post, post_rd_valid=ra)
        if (not isinstance(row["expected"], dict) or
                any(type(value) is not int for value in row["expected"].values()) or row["expected"] != expected):
            errors.append(dict(row=row["id"], expectedFromSpec=expected, recorded=row["expected"]))
    if seen != expected_inputs:
        errors.append(dict(reason="missing inputs", inputs=sorted(expected_inputs - seen)))
    return dict(passed=not errors, checked=len(seen), specificationRows=len(rules), errors=errors,
                humanReview="unverified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    spec, oracle = SPEC.read_bytes(), ORACLE.read_bytes()
    report = audit(spec.decode("utf8"), json.loads(oracle))
    report["inputSha256"] = {str(p.relative_to(ROOT).as_posix()): sha256(data).hexdigest()
                             for p, data in ((SPEC, spec), (ORACLE, oracle))}
    output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        args.report.write_text(output, encoding="utf8")
    print(output, end="")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
