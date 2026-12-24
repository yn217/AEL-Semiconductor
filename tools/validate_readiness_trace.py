#!/usr/bin/env python3
"""Validate the bounded readiness trace matrix (not product acceptance)."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

MATRIX = "docs/readiness-trace-matrix.json"
SOURCES = {
    "prd": "docs/01-product-requirements.md",
    "ui": "docs/03-workbench.md",
    "fifo": "examples/sync_fifo/specs/fifo.md",
    "base_at": "docs/05-acceptance.md",
    "dev": "docs/11-mvp-implementation-plan.md",
    "DT": "docs/33-decision-table-workbench.md",
    "OPC": "docs/34-operation-combination-workbench.md",
    "EXP": "docs/35-operation-extraction-and-exploration.md",
    "GREV": "docs/36-specification-gap-review-workbench.md",
    "rem": "tests/contracts/remaining-work.json",
}
# REV-04 in round1 is a partial proposal, not an approved normative mapping.
DEFERRED = {
    "AT-028": ("M4",), "AT-029": ("M3",),
    "OPC-AT-03": ("M5",), "OPC-AT-04": ("M3", "M5"),
    "OPC-AT-09": ("M3",), "EXP-AT-01": ("M3",),
    "EXP-AT-02": ("M4",), "EXP-AT-06": ("M3",),
    "EXP-AT-07": ("M4",), "EXP-D01": ("M3",),
}
SCOPES = {"MVP", "MVP_PARTIAL", "LATER", "SCOPE_UNDECIDED"}
PARTIAL_AT = {"OPC-AT-08", "OPC-D03", "OPC-D06",
              "EXP-AT-03", "EXP-AT-04", "EXP-AT-05", "EXP-AT-08",
              "EXP-AT-09", "EXP-AT-10", "EXP-D02", "EXP-D03", "EXP-D04",
              "EXP-D05", "EXP-D06", "EXP-D07"}


def read_json(path: Path):
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"duplicate JSON key: {key}")
            obj[key] = value
        return obj
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def blob_sha(path: Path) -> str:
    data = path.read_bytes()
    # These pinned specification files are Git text blobs. Windows checkout
    # may materialize CRLF even when the committed blob uses LF.
    if path.suffix.lower() in {".md", ".json"}:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def definitions(root: Path):
    """Extract *declarations*, not every mention, in explicitly supported sources."""
    found = {"requirements": {}, "acceptance": {}, "devTasks": {}, "remaining": {}}

    def add(group, uid, path, locator, **extra):
        if uid in found[group]:
            raise ValueError(f"duplicate definition {uid}: {path}")
        found[group][uid] = {"source": {"path": path, **locator}, **extra}

    for key, path in SOURCES.items():
        if key == "rem":
            for ix, item in enumerate(read_json(root / path)["items"]):
                add("remaining", item["id"], path, {"pointer": f"/items/{ix}"},
                    stage=item["stage"], priority=item["priority"], sourceStatus=item["status"])
            continue
        for lineno, line in enumerate((root / path).read_text(encoding="utf-8").splitlines(), 1):
            loc = {"line": lineno}
            if key == "prd":
                m = re.match(r"^\|\s*(PRD-\d{3})\s*\|\s*(MUST|SHOULD)\s*\|", line)
                if m:
                    add("requirements", m[1], path, loc, priority=m[2])
            elif key == "ui":
                m = re.match(r"^(?:-\s+)?(UI-\d{3})\s+(MUST|SHOULD):", line)
                if m:
                    add("requirements", m[1], path, loc, priority=m[2])
            elif key == "fifo":
                m = re.match(r"^###\s+(REQ-FIFO-\d{3})\s", line)
                if m:
                    add("requirements", m[1], path, loc, priority="FIXTURE")
            elif key == "base_at":
                m = re.match(r"^\|\s*(AT-\d{3})\s*\|", line)
                if m:
                    add("acceptance", m[1], path, loc)
            elif key == "dev":
                m = re.match(r"^\|\s*(DEV-\d{3})\s*\|[^|]*\|([^|]*)\|", line)
                if m:
                    deps = []
                    raw = m[2].strip()
                    if raw != "なし":
                        for token in raw.split(","):
                            parts = re.fullmatch(r"(\d{3})(?:[–〜-](\d{3}))?", token.strip())
                            if not parts:
                                raise ValueError(f"unrecognized DEV dependency {token!r}")
                            lo = int(parts[1])
                            hi = int(parts[2] or parts[1])
                            if lo > hi:
                                raise ValueError(f"reversed DEV dependency range {token!r}")
                            deps.extend(f"DEV-{n:03d}" for n in range(lo, hi + 1))
                    add("devTasks", m[1], path, loc, dependsOn=deps)
            elif key in {"DT", "OPC", "EXP", "GREV"}:
                m = re.match(rf"^({key}-AT-\d{{2}})(?:[: ]|$)", line)
                if m:
                    add("acceptance", m[1], path, loc)
                elif re.match(rf"^{key}-D\d{{2}}\s", line):
                    for uid in re.findall(rf"\b{key}-D\d{{2}}\b", line):
                        add("acceptance", uid, path, loc)
    return found


def validate(root: Path, matrix=None):
    errors = []
    warnings = []
    if matrix is None:
        matrix = read_json(root / MATRIX)
    if matrix.get("status") != "candidate-not-approved":
        errors.append("matrix must remain candidate-not-approved")
    pins = matrix.get("sourceBlobs", {})
    required_pins = set(SOURCES.values()) | {
        "AGENTS.md", "docs/specification-cross-review-round1.md",
        "docs/unified-implementation-task-contract.md", "docs/implementation-readiness-gate.md",
    }
    if set(pins) != required_pins:
        errors.append("source pin set differs from bounded source policy")
    for path in sorted(required_pins):
        if path not in pins or not (root / path).is_file():
            errors.append(f"missing pinned source: {path}")
        elif blob_sha(root / path) != pins[path]:
            errors.append(f"stale source blob: {path}")
    if not re.fullmatch(r"[0-9a-f]{40}", str(matrix.get("baselineCommit", ""))):
        errors.append("invalid baselineCommit")
    source = definitions(root)
    index = {}
    for group, declared in source.items():
        rows = matrix.get(group, [])
        ids = [row["id"] for row in rows]
        dup = sorted(uid for uid, n in Counter(ids).items() if n != 1)
        if dup:
            errors.append(f"{group}: duplicate rows {dup}")
        if set(ids) != set(declared):
            errors.append(f"{group}: missing={sorted(set(declared)-set(ids))} extra={sorted(set(ids)-set(declared))}")
        index[group] = {row["id"]: row for row in rows}
        for uid, row in index[group].items():
            if uid in declared:
                for key, expected in declared[uid].items():
                    if row.get(key) != expected:
                        errors.append(f"{uid}: source field {key} differs")
            if row.get("reviewState") != "unreviewed":
                errors.append(f"{uid}: candidate reviewState must be unreviewed")
            if row.get("verdict") != "not_run":
                errors.append(f"{uid}: acceptance evidence must be not_run")
    dev, rem, ats, req = (index[x] for x in ("devTasks","remaining","acceptance","requirements"))

    def refs(row, field, target):
        values = row.get(field, [])
        if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
            errors.append(f"{row['id']}: invalid reference list {field}")
            return []
        if len(values) != len(set(values)):
            errors.append(f"{row['id']}: duplicate {field}")
        unknown = sorted(set(values) - set(target))
        if unknown:
            errors.append(f"{row['id']}: unknown {field} {unknown}")
        return values

    for uid, row in ats.items():
        scope = row.get("scope")
        d, r = refs(row, "devRefs", dev), refs(row, "remRefs", rem)
        if scope not in {"MVP","MVP_PARTIAL","LATER"} or not row.get("scopeNote"):
            errors.append(f"{uid}: unresolved acceptance scope metadata")
        if uid in DEFERRED:
            if scope != "LATER" or d or tuple(row.get("targetStages", [])) != DEFERRED[uid]:
                errors.append(f"{uid}: deferred acceptance promoted or stages changed")
            if not r or any(rem.get(x, {}).get("stage") not in DEFERRED[uid] for x in r):
                errors.append(f"{uid}: deferred REM scope differs")
        else:
            if scope not in {"MVP","MVP_PARTIAL"} or not d or not r or row.get("targetStages") != ["MVP"]:
                errors.append(f"{uid}: applicable acceptance unmapped")
            if any(rem.get(x, {}).get("stage") not in {"M0","M1","M2"} for x in r):
                errors.append(f"{uid}: later REM mixed into MVP")
        if uid in PARTIAL_AT and scope != "MVP_PARTIAL":
            errors.append(f"{uid}: finite/partial acceptance promoted to unrestricted scope")
        if scope == "MVP_PARTIAL" and len(row.get("scopeNote", "")) < 12:
            errors.append(f"{uid}: partial scope needs concrete boundary")

    for uid, row in req.items():
        scope = row.get("scope")
        t, d, r = refs(row, "acceptanceRefs", ats), refs(row, "devRefs", dev), refs(row, "remRefs", rem)
        if scope not in SCOPES or not row.get("coverageNote"):
            errors.append(f"{uid}: missing explicit scope/coverage note")
        if uid == "UI-006" and scope != "SCOPE_UNDECIDED":
            errors.append("UI-006: unresolved READY-01 scope must remain undecided")
        if row.get("priority") in {"MUST","FIXTURE"} and scope not in {"MVP","MVP_PARTIAL"}:
            errors.append(f"{uid}: MUST/fixture lost from MVP")
        if scope in {"MVP","MVP_PARTIAL","SCOPE_UNDECIDED"}:
            if not t or not d or not r:
                errors.append(f"{uid}: requirement has uncovered trace fields")
            if any(ats.get(x, {}).get("scope") == "LATER" for x in t):
                errors.append(f"{uid}: later acceptance counted toward MVP trace")
            if any(rem.get(x, {}).get("stage") not in {"M0","M1","M2"} for x in r):
                errors.append(f"{uid}: later REM mixed into MVP trace")
        elif scope == "LATER" and (d or not r
              or any(rem.get(x, {}).get("stage") in {"M0","M1","M2"} for x in r)
              or any(ats.get(x, {}).get("scope") != "LATER" for x in t)):
            errors.append(f"{uid}: deferred requirement not isolated")
    # Verify the v0.97 candidate allocation too, independently of our generated matrix.
    rem_candidate = {}
    task_contract = (root / "docs/unified-implementation-task-contract.md").read_text(encoding="utf-8")
    for line in task_contract.splitlines():
        m = re.match(r"^\|(\d{3})\|[^|]*\|([0-9,]+)\|", line)
        if m:
            key = "DEV-" + m[1]
            if key in rem_candidate:
                errors.append(f"duplicate v0.97 mapping: {key}")
            rem_candidate[key] = {"REM-" + n for n in m[2].split(",")}
    if set(rem_candidate) != set(dev):
        errors.append("v0.97 mapping source differs from DEV set")
    all_mapped_rem = set()
    for uid, row in dev.items():
        refs(row, "dependsOn", dev)
        mapped = refs(row, "remRefs", rem)
        all_mapped_rem.update(mapped)
        if set(mapped) != rem_candidate.get(uid, set()):
            errors.append(f"{uid}: REM mapping differs from v0.97 candidate")
        t = refs(row, "acceptanceRefs", ats)
        if set(t) != {a for a, x in ats.items() if uid in x.get("devRefs", [])}:
            errors.append(f"{uid}: acceptance linkage is not reciprocal")
        if not t and not row.get("otherEvidence"):
            errors.append(f"{uid}: no candidate acceptance or other evidence")
    expected_rem = {uid for uid, row in rem.items() if row["stage"] in {"M0","M1","M2"}}
    if all_mapped_rem != expected_rem:
        errors.append(f"DEV to REM coverage: missing={sorted(expected_rem-all_mapped_rem)} extra={sorted(all_mapped_rem-expected_rem)}")
    for uid, row in rem.items():
        d = refs(row, "devRefs", dev)
        if set(d) != {k for k, x in dev.items() if uid in x.get("remRefs", [])}:
            errors.append(f"{uid}: DEV linkage is not reciprocal")
        if row["sourceStatus"] != "open":
            warnings.append(f"{uid}: source state changed; candidate does not prove closure")

    done, waves = set(), []
    while len(done) < len(dev):
        available = sorted(uid for uid, row in dev.items() if uid not in done and set(row.get("dependsOn", [])) <= done)
        if not available:
            errors.append("DEV dependency cycle or unknown dependency")
            break
        waves.append(available)
        done.update(available)
    linked_at = {a for x in req.values() for a in x.get("acceptanceRefs", [])}
    no_requirement_backlink = sorted(a for a in ats if a not in linked_at)
    warnings.extend([
        "Bounded ID declaration parser only; other docs, narrative and semantics are not audited.",
        "Mapping candidates are unapproved; coverage links are not evidence of test completeness or PASS.",
        "Full R2 section/requirement review, independent approval and actual DUT/product tests remain open.",
    ])
    return {
        "check": "readiness-trace-structure", "structuralStatus": "FAIL" if errors else "PASS",
        "formalReadiness": "NOT_READY", "counts": {k: len(v) for k,v in index.items()},
        "acceptanceScopes": dict(sorted(Counter(r.get("scope", "missing") for r in ats.values()).items())),
        "requirementScopes": dict(sorted(Counter(r.get("scope", "missing") for r in req.values()).items())),
        "mappedMvpRemaining": len(all_mapped_rem & expected_rem),
        "laterRemaining": len(set(rem) - expected_rem), "declaredSourceCount": len(pins),
        "acceptanceWithoutExplicitRequirementBacklink": no_requirement_backlink,
        "waves": waves, "errors": errors, "warnings": warnings,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--strict-readiness", action="store_true",
                        help="exit 2 on structurally valid but unapproved matrix")
    args = parser.parse_args()
    try:
        report = validate(args.root)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        report = {"check": "readiness-trace-structure", "structuralStatus": "FAIL",
                  "formalReadiness": "NOT_READY", "errors": [str(exc)]}
    output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    print(json.dumps(report, ensure_ascii=True, indent=2))
    if args.output:
        args.output.write_text(output, encoding="utf-8")
    if report["structuralStatus"] == "FAIL":
        return 1
    return 2 if args.strict_readiness else 0


if __name__ == "__main__":
    raise SystemExit(main())
