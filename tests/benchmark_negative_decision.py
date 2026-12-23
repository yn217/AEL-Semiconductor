"""Measure SEC-015 on 500/1000/2000-page synthetic scopes: check time, peak RSS, negative count, review obligations.

Assumptions (not real specs): 5 elements per page, one perspective each, every element carries one negative decision
(alternating NO_REQUIREMENT / NOT_APPLICABLE), every 7th has a bad quote. Each size runs in its own process.
No threshold is set: thresholds are approved after measurement.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import negative_decision as N
from benchmark_document_structure import peak_rss_bytes

PER_PAGE = 5
RULES = {"R": dict(perspectiveId="P", perspectiveRevision=1,
                   appliesWhen=dict(op="eq", fact="clock", value="async"))}
FACTS = {"clock": dict(value="sync", approved=True)}


def fixture(pages):
    n = pages * PER_PAGE
    occurrences = {"O%06d" % i: dict(text="text %d body" % i, version=1) for i in range(n)}
    evidence = {"E%06d" % i: dict(occurrenceId="O%06d" % i, quote="body" if i % 7 else "absent", locatorRef="L")
                for i in range(n)}
    decisions = []
    for i in range(n):
        na = i % 2
        decisions.append(dict(
            obligationId="B%06d" % i, occurrenceId="O%06d" % i, perspectiveId="P", perspectiveRevision=1,
            disposition="NOT_APPLICABLE" if na else "NO_REQUIREMENT", reviewState="PENDING",
            negativeDecision=dict(scope="LOCAL_OCCURRENCE", reasonCode="NO_LOCAL_NORMATIVE_STATEMENT", reason="r",
                                  evidenceRefs=["E%06d" % i], searchedOccurrenceRefs=["O%06d" % i],
                                  unresolvedReferenceRefs=[], applicabilityRuleRef="R" if na else None)))
    return dict(occurrences=occurrences, perspectives={"P": 1}, evidence=evidence), decisions


def run(pages):
    start = time.perf_counter()
    ctx, decisions = fixture(pages)
    t_fixture = time.perf_counter() - start
    start = time.perf_counter()
    invalid = accepted = 0
    obligations = []
    for d in decisions:
        issues = N.decision_issues(d, ctx) + N.applicability_issues(d, RULES, FACTS)
        if issues:
            invalid += 1
        else:
            accepted += 1
            obligations.append(N.review_obligation(d))
    t_check = time.perf_counter() - start
    n = len(decisions)
    expected_invalid = len(range(0, n, 7))
    ok = invalid == expected_invalid and accepted + invalid == n and len(obligations) == accepted
    print(json.dumps(dict(pages=pages, decisions=n, negativeCount=n, accepted=accepted, invalid=invalid,
                          reviewObligations=len(obligations), fixtureS=round(t_fixture, 3), checkS=round(t_check, 3),
                          peakRssMiB=round(peak_rss_bytes() / 2**20, 1), consistent=ok)))
    return ok


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pages", type=int)
    args = parser.parse_args()
    if args.pages:
        sys.exit(0 if run(args.pages) else 1)
    for pages in (500, 1000, 2000):
        done = subprocess.run([sys.executable, __file__, "--pages", str(pages)])
        if done.returncode:
            sys.exit(done.returncode)


if __name__ == "__main__":
    main()
