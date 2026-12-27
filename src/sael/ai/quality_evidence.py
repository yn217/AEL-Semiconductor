"""Evaluate recorded AI runs against independently supplied, versioned labels.

Reviewer identities are declarations. This module cannot authenticate people
or establish that reviewers actually worked independently.
"""
import hashlib
import json
from . import ai_quality_regression as quality


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8")
    return hashlib.sha256(raw).hexdigest()


def evaluate(gold, run, source_texts):
    """Score a pinned run only after independent labels and source provenance are supplied."""
    cases = gold["cases"]
    ids = [c["id"] for c in cases]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("nonempty unique gold cases required")
    gold_payload = {k: v for k, v in gold.items() if k != "digest"}
    if gold.get("digest") != digest(gold_payload) or run.get("goldDigest") != gold["digest"]:
        raise ValueError("gold digest mismatch")
    if any(not gold.get(k) or run.get(k) != gold[k] for k in ("snapshotId", "profileId")):
        raise ValueError("snapshot/profile mismatch")
    reviewers = gold.get("reviewers", [])
    if len(reviewers) != 2 or any(not r.get("id") or not r.get("labelDigest") for r in reviewers):
        raise ValueError("two independently supplied label sets required")
    if reviewers[0]["id"] == reviewers[1]["id"] or run.get("generatorId") in {r["id"] for r in reviewers}:
        raise ValueError("reviewer identities must differ from each other and generator")
    if not run.get("generatorId"):
        raise ValueError("generator identity required")
    for field in ("id", "modelVersion", "promptVersion", "retrievalDigest", "policyDigest", "limits", "evidenceClass"):
        if not run.get(field):
            raise ValueError("missing run provenance: " + field)
    disagreements = []
    for r in reviewers:
        if set(r.get("labels", {})) != set(ids) or digest(r["labels"]) != r["labelDigest"]:
            raise ValueError("incomplete or changed reviewer labels")
    for case in cases:
        cid = case["id"]
        a, b = (set(r["labels"][cid]) for r in reviewers)
        required = {item["id"] for item in case.get("required", [])}
        if a != b:
            disagreements.append(dict(caseId=cid, onlyA=sorted(a-b), onlyB=sorted(b-a)))
            decision = gold.get("adjudications", {}).get(cid, {})
            if not decision.get("actor") or not decision.get("reason") or set(decision.get("labels", [])) != required:
                raise ValueError("unresolved independent label disagreement: " + cid)
            if decision["actor"] in {r["id"] for r in reviewers} | {run["generatorId"]}:
                raise ValueError("independent adjudicator required")
        elif a != required:
            raise ValueError("gold requirements differ from independent labels: " + cid)
    entries = run.get("results", [])
    events = run.get("events", [])
    if len(events) != len(entries) or any(
        event.get("sequence") != i or event.get("caseId") != entry.get("caseId") or
        event.get("resultDigest") != digest(entry)
        for i, (event, entry) in enumerate(zip(events, entries), 1)
    ):
        raise ValueError("execution log does not match results")
    if run.get("inputDigest") != digest(run.get("inputPack")):
        raise ValueError("input digest mismatch")
    leak = quality.gold_leaks(run.get("inputPack") or {}, dict(goldDigest=gold["digest"],
                              goldIds=[i["id"] for c in cases for i in c.get("required", [])]))
    if leak["leaked"]:
        raise ValueError("gold leaked into generation input")
    invalid, verified = [], []
    for entry in entries:
        cleaned = []
        for candidate in entry.get("candidates", []):
            text = source_texts.get(candidate.get("sourceRef"))
            actual = hashlib.sha256(text.encode("utf8")).hexdigest() if isinstance(text, str) else None
            anchor = candidate.get("anchor")
            if not actual or actual != candidate.get("sourceDigest") or not anchor or anchor not in text:
                invalid.append(dict(caseId=entry["caseId"], anchor=anchor))
            else:
                cleaned.append(candidate)
        verified.append(dict(entry, candidates=cleaned))
    scored = quality.score(cases, verified)
    return dict(goldDigest=gold["digest"], runDigest=digest(run), metrics=scored["metrics"],
                gates=scored["gates"], reviewerDisagreements=disagreements, provenanceFailures=invalid,
                evidenceClass=run["evidenceClass"], independentlyAuthenticated=False, published=False)
