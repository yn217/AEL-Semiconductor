"""docs/88 IP oracle quality checks over local specification vectors.

The catalog remains a review candidate set. Evaluating a supplied local
vector does not execute RTL or approve gold.
"""
from copy import deepcopy
import re

from sael.verification.ip_oracle_contract import evaluate_local, scenario_inventory
from sael.verification.ip_oracle_runner import ROOT, SPECS


def _source_anchors(ip, refs):
    path = SPECS[ip][0]
    lines = (ROOT / path).read_text(encoding="utf8").splitlines()
    anchors = []
    for ref in refs:
        matches = [i for i, line in enumerate(lines)
                   if re.match(r"^#{2,4}\s+" + re.escape(ref) + r"\b", line)]
        if len(matches) != 1:
            raise ValueError("requirement section is missing or ambiguous: " + ref)
        start = matches[0]
        level = len(lines[start]) - len(lines[start].lstrip("#"))
        end = start + 1
        while end < len(lines):
            heading = re.match(r"^(#{1,6})\s+", lines[end])
            if heading and len(heading[1]) <= level:
                break
            end += 1
        anchors.append(dict(requirementRef=ref, path=path, startLine=start + 1, endLine=end,
                            text="\n".join(lines[start:end]).rstrip()))
    return anchors


def quality_inventory():
    """Return source-linked candidates with their unexecuted review status."""
    rows = scenario_inventory()
    for row in rows:
        row["sourceAnchors"] = _source_anchors(row["ip"], row["requirementRefs"])
        row["semanticReview"] = "pending_independent_review"
    return dict(status="candidates", scenarios=rows,
                ipCount=len({r["ip"] for r in rows}), scenarioCount=len(rows),
                rtlExecution="not_run", independentGold="unapproved", integration="not_integrated")


def assess_local_pair(control, fault, intended_checkpoint):
    """Assess an injected observation fault using an identical local input.

    Only observations may differ. A successful check is evidence about the
    local checker, never an RTL mutation kill or an approved gold result.
    """
    def outcome(status, reason, normal=None, mutant=None):
        return dict(status=status, reason=reason, control=normal, fault=mutant,
                    rtlMutationResult="not_run", goldApproval="unapproved")

    if not isinstance(intended_checkpoint, str) or not intended_checkpoint:
        return outcome("unknown", "intended checkpoint required")
    if not isinstance(control, dict) or not isinstance(fault, dict):
        return outcome("unknown", "pair inputs must be objects")
    if not control.get("snapshotId") or control.get("snapshotId") != fault.get("snapshotId"):
        return outcome("unknown", "snapshot mismatch or missing snapshot")
    def basis(request):
        out = deepcopy(request)
        event = out.get("event")
        if isinstance(event, dict):
            event.pop("observed", None)
        return out
    if basis(control) != basis(fault):
        return outcome("unknown", "control and fault inputs differ")
    normal, mutant = evaluate_local(control), evaluate_local(fault)
    if normal["status"] == "fail":
        return outcome("invalid", "control failed", normal, mutant)
    if normal["status"] != "pass" or normal["environmentViolations"]:
        return outcome("unknown", "control not established", normal, mutant)
    if mutant["environmentViolations"] or mutant["status"] == "unknown":
        return outcome("unknown", "fault not evaluable", normal, mutant)
    failed = [r["checkpointId"] for r in mutant["results"] if r["status"] == "fail"]
    if intended_checkpoint not in {r["checkpointId"] for r in normal["results"]}:
        return outcome("unknown", "intended checkpoint absent", normal, mutant)
    if intended_checkpoint in failed:
        return outcome("detected", "intended local checkpoint failed", normal, mutant)
    return outcome("not_detected", "intended local checkpoint did not fail", normal, mutant)
