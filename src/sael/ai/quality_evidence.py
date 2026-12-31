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


def evaluate(gold, run, source_texts, *, known_ids=None):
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
    needles = [gold["digest"], *[i["id"] for c in cases for i in c.get("required", [])]]
    def contains_gold(value):
        if isinstance(value, str):
            return any(n and n in value for n in needles)
        if isinstance(value, dict):
            return any(contains_gold(k) or contains_gold(v) for k, v in value.items())
        if isinstance(value, (list, tuple)):
            return any(contains_gold(v) for v in value)
        return False
    if contains_gold(run.get("inputPack")):
        raise ValueError("gold leaked into generation input")
    supplied = {}
    for unit in (run.get("inputPack") or {}).get("units", []):
        if isinstance(unit, dict) and unit.get("representation", "raw") == "raw":
            supplied.setdefault(unit.get("unitId"), []).append(unit.get("text"))
    invalid, verified = [], []
    for entry in entries:
        cleaned = []
        for candidate in entry.get("candidates", []):
            text = source_texts.get(candidate.get("sourceRef"))
            actual = hashlib.sha256(text.encode("utf8")).hexdigest() if isinstance(text, str) else None
            anchor = candidate.get("anchor")
            reason = ("source_missing" if actual is None else
                      "digest_mismatch" if actual != candidate.get("sourceDigest") else
                      "source_not_in_input" if not any(isinstance(part, str) and part in text
                          and isinstance(anchor, str) and anchor in part
                          for part in supplied.get(candidate.get("sourceRef"), [])) else
                      "anchor_missing" if not isinstance(anchor, str) or not anchor or anchor not in text else None)
            if reason:
                invalid.append(dict(caseId=entry["caseId"], anchor=anchor, reason=reason))
            else:
                cleaned.append(candidate)
        # Failed or unprocessed attempts cannot contribute hits even if a
        # stale response was accidentally included in the execution log.
        if entry.get("status") in ("failed", "unprocessed"):
            cleaned = []
        verified.append(dict(entry, candidates=cleaned))
    # The caller must supply the complete version-pinned ID registry. A set of
    # source texts alone cannot establish whether other referenced IDs exist.
    scored = quality.score(cases, verified, known_ids=known_ids)
    scored["metrics"]["provenanceFailures"] = len(invalid)
    by_id = {entry['caseId']: entry for entry in verified}
    case_results = {}
    for case in cases:
        entry = by_id.get(case['id']) or {}
        status = entry.get('status', 'unprocessed')
        candidates = entry.get('candidates', []) if status in ('ok', 'partial') else []
        unique = {(c['anchor'], c.get('role')): c for c in candidates}
        required = case.get('required') or []
        matches = quality._match_required(required, unique)
        missed = sorted(r['id'] for i, r in enumerate(required) if i not in matches)
        extra = sorted(json.dumps(key, ensure_ascii=False) for key in set(unique) - set(matches.values()))
        case_results[case['id']] = dict(status=status, missedRequired=missed, falsePositives=extra,
            passed=(not missed and not extra and not any(f['caseId'] == case['id'] for f in invalid))
                   if status == 'ok' else None)
    return dict(goldDigest=gold["digest"], runDigest=digest(run), metrics=scored["metrics"],
                snapshotId=run['snapshotId'], profileId=run['profileId'], inputDigest=run['inputDigest'],
                goldVersion=gold.get('version'), cases=case_results,
                gates=scored["gates"], reviewerDisagreements=disagreements, provenanceFailures=invalid,
                evidenceClass=run["evidenceClass"], independentlyAuthenticated=False, published=False)


def compare_reports(baseline, candidate):
    """Compare measured case outcomes only on the same pinned input and gold."""
    return quality.compare_runs(baseline, candidate)


def main(argv=None):
    import argparse
    import sys
    parser = argparse.ArgumentParser(description="Measure a recorded AI run against versioned gold labels")
    parser.add_argument("gold", help="Gold JSON file")
    parser.add_argument("run", help="Recorded run JSON file")
    parser.add_argument("sources", help="JSON mapping source IDs to original text")
    args = parser.parse_args(argv)
    try:
        def read(path):
            with open(path, encoding="utf8") as stream:
                return json.load(stream)
        report = evaluate(read(args.gold), read(args.run), read(args.sources))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
