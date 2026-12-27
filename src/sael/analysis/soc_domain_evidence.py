"""Assess supplied SoC evidence against an explicit, versioned check manifest.

No local IP result, design estimate, or imported CSV implies SoC acceptance.
Evidence is evaluated only for the exact check and scope it names.
"""
import hashlib


DOMAINS = ("performance", "power", "dft", "ras", "chiplet", "coherency")


def assess(manifest, records, artifacts):
    """artifacts maps evidence refs to original bytes. Checks are caller-defined."""
    if not all(manifest.get(k) for k in ("snapshotId", "profileId", "socDigest")):
        raise ValueError("pinned SoC identity required")
    checks = manifest["checks"]
    if set(checks) != set(DOMAINS) or any(not checks[d] for d in DOMAINS):
        raise ValueError("explicit checks required for every domain")
    indexed = {}
    for record in records:
        key = (record.get("domain"), record.get("checkId"))
        indexed.setdefault(key, []).append(record)
    rows = []
    for domain in DOMAINS:
        ids = checks[domain]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate check")
        for check in ids:
            matches = indexed.get((domain, check), [])
            accepted, rejected = [], []
            for record in matches:
                reason = None
                if any(record.get(k) != manifest[k] for k in ("snapshotId", "profileId", "socDigest")):
                    reason = "stale"
                elif record.get("scope") != "soc":
                    reason = "local_scope"
                elif record.get("kind") not in ("simulation", "measurement", "formal", "eda_report"):
                    reason = "not_execution"
                elif record.get("kind") == "eda_report" and record.get("completeScope") is not True:
                    reason = "limited_report"
                else:
                    content = artifacts.get(record.get("artifactRef"))
                    if not isinstance(content, bytes) or hashlib.sha256(content).hexdigest() != record.get("sha256"):
                        reason = "artifact_unverified"
                    elif not record.get("reproCommand") or not record.get("inputDigest"):
                        reason = "reproduction_missing"
                    elif record.get("result") not in ("pass", "fail"):
                        reason = "unjudged"
                    elif not record.get("reviewerId") or record.get("reviewerId") == record.get("actorId") or not record.get("actorId"):
                        reason = "independent_review_missing"
                if reason:
                    rejected.append(dict(id=record.get("id"), reason=reason))
                else:
                    accepted.append(record)
            outcomes = {r["result"] for r in accepted}
            status = ("fail" if "fail" in outcomes else "pass" if "pass" in outcomes else
                      "unknown" if matches else "not_run")
            rows.append(dict(domain=domain, checkId=check, status=status,
                             evidenceIds=[r.get("id") for r in accepted], rejected=rejected))
    statuses = {row["status"] for row in rows}
    verdict = "fail" if "fail" in statuses else "pass" if statuses == {"pass"} else "incomplete"
    return dict(snapshotId=manifest["snapshotId"], profileId=manifest["profileId"],
                socDigest=manifest["socDigest"], verdict=verdict, checks=rows,
                independentIdentityAuthenticated=False)
