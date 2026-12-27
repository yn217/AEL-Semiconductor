"""Candidate questions derived from implicit-gap findings. No approval or source writes."""

from copy import deepcopy

_QUESTIONS = {
    "missing_candidate": ("missing", "Which approved rule specifies the expected behavior?"),
    "conflict_candidate": ("conflict", "Which conflicting rule takes precedence?"),
    "ambiguous": ("ambiguity", "Which interpretation is intended?"),
    "incomplete_search": ("scope", "Which sources or undecided rules must be resolved?"),
}


def questions_from_findings(findings):
    """Return unresolved, evidence-bearing questions for candidate findings only."""
    questions = []
    for finding in findings:
        kind = _QUESTIONS.get(finding.get("classification"))
        if kind is None:
            continue
        questions.append({
            "probeRef": finding["probeRef"],
            "kind": kind[0],
            "question": kind[1],
            "evidence": {
                key: deepcopy(finding.get(key))
                for key in ("sourceAnchorRefs", "missingUnits", "undecidedRules",
                            "alternativeInterpretations", "derivation", "scopeDigest",
                            "searchedVersion")
            },
            "review": "candidate",
            "answer": None,
            "expected": None,
        })
    return questions
