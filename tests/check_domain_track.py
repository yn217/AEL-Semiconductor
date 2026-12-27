"""Verify tests/contracts/domain-implementation-map.json against the repository (issue #39).

Checks that every domain of docs/37-54 is mapped to spec, case IDs, fixture, modules and tests that exist, that no
domain claims independent acceptance or a blanket pass, and that case IDs match hardware-domain-detail-part1/2.json.
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIELDS = ("doc", "domain", "prefix", "constraints", "counterexamples", "fixture", "judgement", "dependsOn", "stage",
          "requirements", "modules", "tests", "productImplementation", "evidence", "independentAcceptance")
STAGE_RE = re.compile(r"依存順 (\d+)/18")
RESULT_TEST_RE = re.compile(r"python (tests/\S+\.py)")
BASIS_RE = re.compile(r"docs/(\S+\.md) (\d+(?:\.\d+)?) 受入ケース (\S+?)\(")


def load(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return json.load(handle)


def check_stage_order(rows):
    errors = []
    stages = {}
    for row in rows:
        match = STAGE_RE.search(row.get("stage", ""))
        if not match:
            errors.append(f"{row.get('prefix', '?')}: stage number missing")
            continue
        stages[row["prefix"]] = int(match.group(1))
    if sorted(stages.values()) != list(range(1, len(rows) + 1)):
        errors.append("stage numbers must be unique and run 1..N")
    for row in rows:
        for dep in row.get("dependsOn", []):
            if row["prefix"] in stages and dep in stages and stages[dep] >= stages[row["prefix"]]:
                errors.append(f"{row['prefix']}: stage {stages[row['prefix']]} is not after dependency {dep} "
                              f"({stages[dep]})")
    return errors


def check_basis(name, counterexample, doc, root=ROOT):
    basis = counterexample.get("basis", "")
    match = BASIS_RE.match(basis)
    if not match:
        return [f"{name}: {counterexample.get('id')} basis format invalid {basis}"]
    file_name, section, case_id = match.groups()
    errors = []
    if file_name != doc:
        errors.append(f"{name}: {case_id} basis points to {file_name}, expected {doc}")
    if case_id != counterexample.get("id"):
        errors.append(f"{name}: basis case {case_id} != {counterexample.get('id')}")
    path = os.path.join(root, "docs", file_name)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        if not re.search(rf"^#+ {re.escape(section)}[ .].*受入", text, re.M):
            errors.append(f"{name}: {case_id} basis section {section} not found in {file_name}")
    return errors


def check_result_commands(name, row, root=ROOT):
    errors = []
    for result in row.get("evidence", {}).get("results", []):
        match = RESULT_TEST_RE.search(result.get("command", ""))
        if not match:
            errors.append(f"{name}: result command has no test file {result.get('command')}")
        elif not os.path.exists(os.path.join(root, match.group(1))):
            errors.append(f"{name}: result test file not found {match.group(1)}")
    return errors


def check():
    errors = []
    mp = load("tests", "contracts", "domain-implementation-map.json")
    errors.extend(check_stage_order(mp["domains"]))
    cases = {}
    for part in ("part1", "part2"):
        for case in load("tests", "contracts", f"hardware-domain-detail-{part}.json")["cases"]:
            cases[case["id"]] = case
    prefixes = {r.get("prefix") for r in mp["domains"]}
    for row in mp["domains"]:
        name = row.get("prefix", "?")
        for field in FIELDS:
            if field not in row:
                errors.append(f"{name}: missing {field}")
        if not os.path.exists(os.path.join(ROOT, "docs", row.get("doc", ""))):
            errors.append(f"{name}: doc not found {row.get('doc')}")
        ids = [c["id"] for c in row.get("counterexamples", [])]
        expected = sorted(i for i, c in cases.items() if c["document"] == row.get("doc"))
        if sorted(ids) != expected:
            errors.append(f"{name}: counterexample IDs {sorted(ids)} != contract {expected}")
        for c in row.get("counterexamples", []):
            if cases.get(c["id"], {}).get("assertion") != c.get("assertion"):
                errors.append(f"{name}: {c.get('id')} assertion mismatch")
            errors.extend(check_basis(name, c, row.get("doc", "")))
        for path in row.get("modules", []) + row.get("tests", []) + row.get("fixture", {}).get("paths", []):
            if not os.path.exists(os.path.join(ROOT, path)):
                errors.append(f"{name}: path not found {path}")
        if not row.get("tests"):
            errors.append(f"{name}: no tests")
        if row.get("independentAcceptance", {}).get("state") != "not_done":
            errors.append(f"{name}: independentAcceptance must be not_done")
        if row.get("productImplementation", {}).get("state") not in ("library_only", "none"):
            errors.append(f"{name}: productImplementation must not claim an integrated product")
        if not row.get("evidence", {}).get("commit"):
            errors.append(f"{name}: evidence.commit missing")
        for dep in row.get("dependsOn", []):
            if dep not in prefixes:
                errors.append(f"{name}: unknown dependency {dep}")
        errors.extend(check_result_commands(name, row))
    if len(mp["domains"]) != 18 or len(prefixes) != 18:
        errors.append(f"expected 18 domains, got {len(mp['domains'])}")
    if mp.get("blanketPass") is not False:
        errors.append("blanketPass must be false")
    return errors


if __name__ == "__main__":
    problems = check()
    for problem in problems:
        print("FAIL", problem)
    print("domain track:", "FAIL" if problems else "OK")
    sys.exit(1 if problems else 0)
