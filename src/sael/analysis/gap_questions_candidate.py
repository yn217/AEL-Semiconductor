"""Candidate questions derived from implicit-gap findings. No approval or source writes."""

from copy import deepcopy
import hashlib
import json

_QUESTIONS = {
    "missing_candidate": ("missing", "Which approved rule specifies the expected behavior?"),
    "conflict_candidate": ("conflict", "Which conflicting rule takes precedence?"),
    "ambiguous": ("ambiguity", "Which interpretation is intended?"),
    "incomplete_search": ("scope", "Which sources or undecided rules must be resolved?"),
}

_MANUAL_QUESTIONS = {
    'no_expectation': ('missing', 'このケースで規定する期待はどの仕様にありますか。'),
    'missing_value': ('missing', 'この観測点の期待は何ですか。'),
    'missing_basis': ('scope', 'この期待の根拠となる仕様原文はどこですか。'),
    'unresolved_basis': ('scope', '参照先の原文と適用範囲を確認できますか。'),
    'conflicting_literals': ('conflict', '競合する期待のどちらを適用しますか。優先順位の根拠は何ですか。'),
    'discontinuous_literals': ('conflict', '期待の連続性を定める規則は何ですか。'),
}


def question_for_manual_gap(gap):
    """Describe the existing diagnostic for review, preserving its source links.

    The diagnostic does not establish a normative answer. Text interpretation
    requires independent readings and is never inferred from RTL or literals.
    """
    kind, question = _MANUAL_QUESTIONS.get(gap.get('code'),
        ('scope', '対象と根拠を確認できますか。'))
    return dict(kind=kind, question=question, resolved=False, answer=None, expected=None,
        review='candidate', gapRef=gap['id'],
        evidence=dict(caseRefs=deepcopy(gap.get('caseRefs', [])),
            expectationRefs=deepcopy(gap.get('expectationRefs', [])),
            sourceAnchorRefs=deepcopy(gap.get('sourceAnchorRefs', [])),
            expectations=deepcopy(gap.get('expectations', [])),
            snapshotId=gap.get('snapshotId'), profileId=gap.get('profileId')))


def questions_from_findings(findings):
    """Return unresolved, evidence-bearing questions without choosing a reading.

    A missing target is a scope question, never an inferred specification value.
    Interpretation candidates are supplied by the source analysis, not invented here.
    """
    questions = []
    for finding in findings:
        kind = _QUESTIONS.get(finding.get("classification"))
        if kind is None:
            continue
        probe = finding.get("probe") or {}
        missing_target = any(not probe.get(k) for k in
            ("targetKey", "caseRef", "observableRef", "phase"))
        if missing_target:
            kind = ("target_unknown", "Which target, case, observable and phase does the text apply to?")
        target = {k: deepcopy(probe.get(k)) for k in
                  ("targetKey", "caseRef", "observableRef", "phase", "viewpoint")}
        identity = [finding.get("probeRef"), finding.get("searchedVersion"),
                    finding.get("scopeDigest"), kind[0]]
        question_id = "GQ-" + hashlib.sha256(
            json.dumps(identity, ensure_ascii=False, separators=(",", ":")).encode("utf8")).hexdigest()[:20].upper()
        questions.append({
            "questionId": question_id,
            "probeRef": finding["probeRef"],
            "kind": kind[0],
            "question": kind[1],
            "target": target,
            "resolved": False,
            "evidence": {
                key: deepcopy(finding.get(key))
                for key in ("sourceAnchorRefs", "missingUnits", "undecidedRules",
                            "alternativeInterpretations", "derivation", "scopeDigest",
                            "searchedVersion", "interpretationCandidates", "ruleEvidence")
            },
            "review": "candidate",
            "answer": None,
            "expected": None,
        })
    return questions
