"""Candidate contract for AI verification-item generation (docs/81 7.2).

Candidate-only: nothing here approves or registers a pattern, and RTL is never
used to fill expectations.
"""
from functools import lru_cache
import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = Path(__file__).resolve().parent / "schemas/ai-verification-generation-candidate.schema.json"


@lru_cache(maxsize=1)
def _validators():
    defs = json.loads(SCHEMA.read_text("utf8"))["$defs"]
    return {name: Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": defs})
            for name in ("generationRequest", "patternCandidate")}


def _schema_errors(name, value):
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
            for e in sorted(_validators()[name].iter_errors(value), key=lambda e: list(map(str, e.absolute_path)))]


def validate_request(request):
    """Return a list of problems; empty means the request is well formed."""
    errors = _schema_errors("generationRequest", request)
    if errors:
        return errors
    key = request["targetKey"]
    if key["obligationId"] not in request["obligationRefs"]:
        errors.append("targetKey.obligationId is not in obligationRefs")
    if key.get("caseId") != request.get("caseRef"):
        errors.append("targetKey.caseId and caseRef differ")
    if "expectationId" in key and key["expectationId"] not in request["expectationRefs"]:
        errors.append("targetKey.expectationId is not in expectationRefs")
    return errors


def validate_candidate(candidate, request):
    """Check a candidate against its request.

    Returns {"problems": [...], "status": ...}. status is "rejected" on any
    problem, "not_executable" for TBD expectations (never registrable as an
    executable expectation) and "candidate" otherwise. Nothing is approved.
    """
    problems = validate_request(request)
    if problems:
        return {"problems": ["request: " + p for p in problems], "status": "rejected"}
    problems = _schema_errors("patternCandidate", candidate)
    if not problems:
        if not set(candidate["obligationRefs"]) <= set(request["obligationRefs"]):
            problems.append("obligationRefs outside the request")
        if not set(candidate["requirements"]) <= set(request["requirementRefs"]):
            problems.append("requirements outside the request")
        if request["targetKey"]["profileId"] not in candidate["profiles"]:
            problems.append("profiles do not include the target profile")
        if candidate["method"] not in request["methodCandidates"]:
            problems.append("method is not in methodCandidates")
        stimulus = {s["id"] for s in candidate["stimulus"]}
        for item in candidate["expected"]:
            if item["stimulusRef"] not in stimulus:
                problems.append(f"expected {item['id']} references unknown stimulus {item['stimulusRef']}")
            if not set(item["obligationRefs"]) <= set(candidate["obligationRefs"]):
                problems.append(f"expected {item['id']} obligationRefs outside the candidate")
        unknown = set(candidate["sourceAnchorRefs"]) - set(request["approvedSpecAnchors"])
        if candidate["expectedOrigin"] == "approved_spec" and unknown:
            problems.append("approved_spec sourceAnchorRefs not in approvedSpecAnchors")
    if problems:
        return {"problems": problems, "status": "rejected"}
    status = "not_executable" if candidate["expectedOrigin"] == "TBD" else "candidate"
    return {"problems": [], "status": status}
