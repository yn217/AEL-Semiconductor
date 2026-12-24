#!/usr/bin/env python3
"""Check source-anchored obligations in the bounded v0.99b overlay."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from validate_readiness_trace import blob_sha, read_json, validate as validate_base

MATRIX = "docs/readiness-trace-matrix.json"
BASE_RESULT = "tests/readiness/readiness-trace-baseline-result.json"
OVERLAY = "docs/readiness-detail-obligations.json"
FAMILIES = {
    "DT": ("docs/33-decision-table-workbench.md", ((3,45),(57,70))),
    "OPC": ("docs/34-operation-combination-workbench.md", ((3,130),(145,152))),
    "EXP": ("docs/35-operation-extraction-and-exploration.md", ((3,43),(57,61))),
    "GREV": ("docs/36-specification-gap-review-workbench.md", ((3,31),(42,45))),
}
SUPPORT = {
    "docs/combination-digest-impact-contract.md",
    "docs/combination-identity-review-contract.md",
    "docs/combination-api-storage-contract.md",
    "docs/combination-record-contract.md",
    "docs/condition-partition-exploration-contract.md",
    "docs/07-workbench-interaction-detail.md",
    "docs/01-product-requirements.md",
}
EXPECTED_PINS = {MATRIX, BASE_RESULT, "tools/validate_readiness_trace.py"} | SUPPORT | {
    p for p, _ in FAMILIES.values()
}


def excerpt_hash(root: Path, path: str, start: int, end: int):
    lines = (root / path).read_text(encoding="utf-8").splitlines()
    if type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(lines):
        raise ValueError(f"invalid source range {path}:{start}-{end}")
    return hashlib.sha256("\n".join(lines[start-1:end]).encode("utf-8")).hexdigest()


def validate(root: Path, overlay=None):
    errors = []
    if overlay is None:
        overlay = read_json(root / OVERLAY)
    if overlay.get("status") != "candidate-not-approved":
        errors.append("overlay must remain candidate-not-approved")
    if overlay.get("version") != "0.99b":
        errors.append("unsupported overlay version")
    if overlay.get("baseMatrix") != MATRIX or overlay.get("baseResult") != BASE_RESULT:
        errors.append("baseline files must use fixed paths")
    if not re.fullmatch(r"[0-9a-f]{40}", str(overlay.get("baselineCommit", ""))):
        errors.append("invalid baseline commit")
    pins = overlay.get("sourceBlobs", {})
    if set(pins) != EXPECTED_PINS:
        errors.append("source pin set differs from bounded source policy")
    for path in sorted(EXPECTED_PINS):
        if path not in pins or not (root / path).is_file():
            errors.append(f"missing source pin/file: {path}")
        elif blob_sha(root / path) != pins[path]:
            errors.append(f"source blob drift: {path}")

    base = read_json(root / MATRIX)
    base_result = validate_base(root, base)
    if base_result["structuralStatus"] != "PASS":
        errors.append("underlying v0.99a structural check failed")
        errors.extend("base: " + e for e in base_result.get("errors", []))
    if base_result != read_json(root / BASE_RESULT):
        errors.append("baseline result changed; recalculate and review")
    ats = {a["id"]: a for a in base["acceptance"]}
    expected = {uid for uid in ats if uid.split("-")[0] in FAMILIES}
    base_req_ids = {r["id"] for r in base["requirements"]}
    base_backlinks = {u for r in base["requirements"] for u in r["acceptanceRefs"]}
    previously_missing = set(ats) - base_backlinks
    links = {}
    source_spans = set()
    ids = set()
    scopes = Counter()
    scope_counts = Counter()
    for row in overlay.get("obligations", []):
        uid = row.get("id", "")
        family = row.get("family")
        if family not in FAMILIES or not re.fullmatch(rf"CAND-{family}-[0-9]{{3}}", uid):
            errors.append(f"{uid}: invalid candidate family/id")
            continue
        if uid in ids or uid in base_req_ids:
            errors.append(f"{uid}: duplicate candidate or collision")
        ids.add(uid)
        if row.get("kind") != "derived-obligation-candidate" or row.get("reviewState") != "unreviewed":
            errors.append(f"{uid}: candidate must be unreviewed")
        if row.get("verdict") != "not_run":
            errors.append(f"{uid}: evidence verdict must be not_run")
        if len(row.get("obligation", "")) < 12 or len(row.get("scopeBoundary", "")) < 12:
            errors.append(f"{uid}: missing concrete obligation/scope boundary")
        evidence = row.get("proposedEvidence", {})
        if any(len(evidence.get(k, "")) < 12 for k in ("positive","negative")):
            errors.append(f"{uid}: missing positive or negative evidence plan")

        primary, local_spans = 0, set()
        allowed_primary_path, allowed_ranges = FAMILIES[family]
        for anchor in row.get("sources", []):
            path, start, end = anchor.get("path"), anchor.get("startLine"), anchor.get("endLine")
            role = anchor.get("role")
            try:
                if path not in EXPECTED_PINS or role not in {"primary","support"}:
                    raise ValueError("unsupported anchor path/role")
                if role == "primary":
                    if path != allowed_primary_path:
                        raise ValueError("primary anchor must come from the family specification")
                    if type(start) is not int or type(end) is not int or not any(lo <= start <= end <= hi for lo,hi in allowed_ranges):
                        raise ValueError("primary range outside normative-body whitelist (acceptance-only/circular anchor)")
                    primary += 1
                elif path not in SUPPORT:
                    raise ValueError("support anchor must come from declared supporting contract")
                item = (path,start,end)
                if item in local_spans:
                    raise ValueError("duplicate anchor")
                local_spans.add(item)
                source_spans.add(item)
                if anchor.get("excerptSha256") != excerpt_hash(root,path,start,end):
                    raise ValueError("source excerpt digest mismatch")
            except (ValueError, OSError) as exc:
                errors.append(f"{uid}: {exc}")
        if not primary:
            errors.append(f"{uid}: missing primary normative-body anchor")

        actual = set()
        for link in row.get("acceptanceLinks", []):
            aid = link.get("id", "")
            if aid in actual:
                errors.append(f"{uid}: duplicate acceptance link {aid}")
            actual.add(aid)
            if aid not in expected or aid.split("-")[0] != family:
                errors.append(f"{uid}: unknown or cross-family acceptance {aid}")
                continue
            original = ats[aid]
            for key in ("scope","targetStages","scopeNote"):
                if link.get(key) != original[key]:
                    errors.append(f"{uid}: {aid} changes baseline {key}")
            links.setdefault(aid, set()).add(uid)
        if not actual:
            errors.append(f"{uid}: no acceptance linkage")
        valid = [ats[a] for a in actual if a in expected]
        linked_scopes = {a["scope"] for a in valid}
        if "LATER" in linked_scopes and len(linked_scopes) > 1:
            errors.append(f"{uid}: later and MVP scope mixed")
        candidate_scope = ("LATER" if linked_scopes == {"LATER"} else
                           "MVP_PARTIAL" if "MVP_PARTIAL" in linked_scopes else "MVP")
        if row.get("scope") != candidate_scope:
            errors.append(f"{uid}: candidate scope differs from linked acceptance")
        scopes[candidate_scope] += 1
        scope_counts[family] += 1
        for field in ("targetStages","devRefs","remRefs"):
            if row.get(field) != sorted({ref for a in valid for ref in a[field]}):
                errors.append(f"{uid}: {field} differs from baseline union")
    uncovered = expected - set(links)
    if uncovered:
        errors.append(f"missing detailed acceptance backlinks: {sorted(uncovered)}")
    still_missing = set(ats) - (base_backlinks | set(links))
    if still_missing:
        errors.append(f"unmapped acceptance IDs after overlay: {sorted(still_missing)}")
    return {
        "check":"readiness-detail-overlay-structure",
        "structuralStatus":"FAIL" if errors else "PASS","formalReadiness":"NOT_READY",
        "baseRequirementIds":len(base_req_ids),"candidateObligations":len(ids),
        "obligationsByFamily":dict(sorted(scope_counts.items())),
        "obligationScopes":dict(sorted(scopes.items())),
        "sourcePins":len(pins),"distinctSourceSpans":len(source_spans),
        "detailedAcceptanceCount":len(expected),"detailedAcceptanceLinked":len(set(links)&expected),
        "baseAcceptanceCount":len(ats),"candidateBacklinkCount":len(base_backlinks|set(links)),
        "previouslyMissingExplicitBacklinks":len(previously_missing),
        "previouslyMissingNowProposed":len(previously_missing&set(links)),
        "stillMissingCandidateBacklinks":sorted(still_missing),
        "unreviewedCandidateObligations":len(ids),
        "candidateLinksByAcceptance":{key:sorted(vals) for key,vals in sorted(links.items())},
        "errors":errors,
        "warnings":[
            "All candidate links and obligations remain unapproved; no acceptance test result or signoff is inferred.",
            "Anchors/sha prove provenance and declaration coverage, not semantic correctness or full-document completeness.",
            "Only the bounded 33–36 detail scope plus enumerated supporting contracts is checked.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--strict-readiness", action="store_true")
    args = parser.parse_args()
    try:
        report=validate(args.root)
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as exc:
        report={"check":"readiness-detail-overlay-structure","structuralStatus":"FAIL",
                "formalReadiness":"NOT_READY","errors":[str(exc)]}
    output=json.dumps(report,ensure_ascii=False,indent=2)+"\n"
    print(json.dumps(report, ensure_ascii=True, indent=2))
    if args.output:
        args.output.write_text(output,encoding="utf-8")
    if report["structuralStatus"]=="FAIL":
        return 1
    return 2 if args.strict_readiness else 0


if __name__=="__main__":
    raise SystemExit(main())
