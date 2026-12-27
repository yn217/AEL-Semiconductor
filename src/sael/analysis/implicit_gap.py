"""Deterministic implicit-specification Gap candidate classifier (EXT-105, docs/implicit-specification-gap-contract.md).

Pure and read-only. Output is a candidate only: nothing is approved, persisted,
or declared "undefined"; a person must confirm through the existing gap_review flow.
RTL, tests and AI guesses are not accepted as evidence (see EVIDENCE_ORIGINS).
"""
from hashlib import sha256
import json

EVIDENCE_ORIGINS = ("requirement", "table", "general_rule", "referenced_doc", "approved_design_contract")
CLASSES = ("defined_direct", "defined_derived", "conflict_candidate", "ambiguous",
           "missing_candidate", "incomplete_search")
PROBE_KEYS = ("targetKey", "scopeDigest", "caseRef", "observableRef", "phase", "viewpoint",
              "requiredSourceRefs", "assumptionRefs")


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def classify(probe, rules, inspected_refs, searched_version):
    """Classify one GapProbe against approved rules. rules: dicts with id, observableRef, phase,
    origin, kind ('direct'|'general'), applies (True|False|None), expected, sourceAnchorRef,
    optional interpretation. Returns a FindingCandidate dict."""
    if any(k not in probe for k in PROBE_KEYS):
        raise ValueError("Invalid GapProbe")
    for rule in rules:
        if rule["origin"] not in EVIDENCE_ORIGINS:
            raise ValueError("Evidence origin not allowed: " + str(rule["origin"]))
    missing = sorted(set(probe["requiredSourceRefs"]) - set(inspected_refs))
    same = [r for r in rules if (r["observableRef"], r["phase"]) == (probe["observableRef"], probe["phase"])]
    undecided = [r["id"] for r in same if r.get("applies") is not True and r.get("applies") is not False]
    applicable = [r for r in same if r["applies"] is True]
    expected = sorted({r["expected"] for r in applicable})
    if missing or undecided:
        cls = "incomplete_search"
    elif not applicable:
        cls = "missing_candidate"
    elif len({r.get("interpretation") for r in applicable if r.get("interpretation")}) > 1:
        cls = "ambiguous"
    elif len(expected) > 1:
        cls = "conflict_candidate"
    else:
        cls = "defined_direct" if any(r["kind"] == "direct" for r in applicable) else "defined_derived"
    return dict(
        probeRef=_digest({k: probe[k] for k in PROBE_KEYS}), classification=cls,
        sourceAnchorRefs=sorted({r["sourceAnchorRef"] for r in applicable}),
        missingUnits=missing, undecidedRules=undecided,
        alternativeInterpretations=expected if cls in ("conflict_candidate", "ambiguous") else [],
        derivation=[r["id"] for r in applicable], scopeDigest=probe["scopeDigest"],
        searchedVersion=searched_version,
        review="candidate", humanConfirmed=False,
        note="Candidate only; absence of evidence is not a confirmed undefined specification.")


def register(probes, rules, inspected_refs, searched_version):
    """Findings for all probes; unjudged (incomplete_search) is counted apart from candidates."""
    findings = [classify(p, rules, inspected_refs, searched_version) for p in probes]
    counts = {c: 0 for c in CLASSES}
    for f in findings:
        counts[f["classification"]] += 1
    return dict(findings=findings, counts=counts, total=len(findings),
                candidates=[f for f in findings if f["classification"] in
                            ("missing_candidate", "conflict_candidate", "ambiguous")])
