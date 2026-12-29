"""Provisional GUI-029 inventory of explicit expectations in local contracts.

The source contracts are test designs. Inventory entries do not imply execution,
review, applicability approval, or full GUI-001–028 specification coverage.
"""

from sael.project.resources import RESOURCE_ROOT
import argparse
import hashlib
import json
from pathlib import Path

from gui_acceptance_gate import validate_obligation

ROOT = RESOURCE_ROOT
LEDGER = ROOT / "tests/contracts/gui-acceptance-obligations.json"
SOURCES = (
    "tests/contracts/gui-work-scenarios.json",
    "tests/contracts/workbench-scenarios.json",
)


def digest(path):
    # Git may check text contracts out with CRLF on Windows.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def build(root=ROOT):
    obligations = []
    revisions = {}
    for source in SOURCES:
        path = root / source
        revision = digest(path)
        revisions[source] = revision
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        for index, scenario in enumerate(data["scenarios"]):
            sid = scenario["id"]
            entries = []
            if source == SOURCES[0]:
                for field in ("start", "roles", "acceptance"):
                    if scenario.get(field):
                        entries.append((field, field, scenario[field], "AT06"))
                for field, prefix in (("steps", "step"), ("panes", "pane"), ("exceptions", "exception"),
                                      ("preserved", "preserved")):
                    for i, value in enumerate(scenario.get(field, [])):
                        rule = f"preserved-{value}" if field == "preserved" else f"{prefix}-{i}"
                        expected = f"保持する項目 {value}" if field == "preserved" else value
                        entries.append((f"{field}/{i}", rule, expected, "AT06"))
                if scenario.get("end"):
                    entries.append(("end", "end", scenario["end"], "AT06"))
                if scenario.get("requiresRealData"):
                    entries.append(("requiresRealData", "real-data", "実データで標準経路を実行", "AT06"))
                for i, rule in enumerate(data.get("common", [])):
                    entries.append((f"@common/{i}", f"common-{rule}", rule, "AT06"))
            else:
                for i, step in enumerate(scenario.get("steps", [])):
                    if "assert" in step:
                        expected = json.dumps(step, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                        entries.append((f"steps/{i}", f"step-{i}", expected, "AT06"))
            for anchor, rule, expected, method in entries:
                oid = f"GUI029-{sid}-{rule}"
                obligations.append(dict(
                    obligationId=oid, specIssueId="GUI-002" if source == SOURCES[0] else "UNASSIGNED",
                    specRevision=revision, ruleId=rule,
                    sourceAnchor=(f"{source}#/{anchor[1:]}" if anchor.startswith("@")
                                  else f"{source}#/scenarios/{index}/{anchor}"),
                    workflowId=sid, microStepId=rule, componentId="workbench",
                    precondition=f"{sid} の契約に記載された開始状態と操作列",
                    expected=expected, severity="major", testMethod=method,
                    fixtureId=scenario.get("fixture") or "UNASSIGNED",
                    applicability="REVIEW_REQUIRED", reviewState="PROPOSED",
                ))
    return dict(schemaVersion=1, provisional=True, sourceRevisions=revisions,
                scope="Explicit local scenario expectations only; no execution evidence",
                unreviewed=dict(specIssues=[f"GUI-{i:03d}" for i in range(1, 29)],
                                migration="GUI-030 確定後に移行義務を追加",
                                remaining="原文の規則・異常系・性能・互換性・重複対応・適用条件・重大度・試験層を独立棚卸し"),
                obligations=obligations)


def validate(ledger, root=ROOT):
    """Reject altered/missing source-derived expectations and duplicate IDs."""
    errors = []
    if not isinstance(ledger, dict):
        return ["ledger must be an object"]
    if ledger.get("provisional") is not True:
        errors.append("initial inventory must remain provisional")
    expected = build(root)
    for field in ("schemaVersion", "sourceRevisions", "scope", "unreviewed"):
        if ledger.get(field) != expected[field]:
            errors.append(f"{field} does not match source inventory")
    actual = ledger.get("obligations")
    if not isinstance(actual, list):
        return errors + ["obligations must be an array"]
    seen = set()
    for item in actual:
        errors.extend(validate_obligation(item))
        if not isinstance(item, dict):
            continue
        oid = item.get("obligationId")
        if not isinstance(oid, str):
            errors.append("invalid obligationId")
        elif oid in seen:
            errors.append(f"duplicate {oid}")
        else:
            seen.add(oid)
    if actual != expected["obligations"]:
        errors.append("obligations differ from explicit source expectations")
    return errors


def load(path=LEDGER, root=ROOT):
    ledger = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    errors = validate(ledger, root)
    if errors:
        raise ValueError("; ".join(errors))
    return ledger


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="regenerate the provisional inventory")
    args = parser.parse_args()
    if args.build:
        LEDGER.write_text(json.dumps(build(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        ledger = load()
        print(f"{len(ledger['obligations'])} proposed obligations; denominator provisional")
