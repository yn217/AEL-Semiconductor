"""Assess supplied SoC evidence against an explicit, versioned check manifest.

No local IP result, design estimate, or imported CSV implies SoC acceptance.
Evidence is evaluated only for the exact check and scope it names.
"""
import hashlib
import json
from pathlib import Path


DOMAINS = ("performance", "power", "dft", "ras", "chiplet", "coherency")
SCOPE_FIELDS = ('instancePath', 'metricId', 'unit', 'criterionRef', 'inputDigest')


def assess(manifest, records, artifacts):
    """Assess only explicitly scoped checks against original artifact bytes."""
    if not all(isinstance(manifest.get(k), str) and manifest[k].strip()
               for k in ("snapshotId", "profileId", "socDigest")):
        raise ValueError("pinned SoC identity required")
    checks = manifest["checks"]
    if set(checks) != set(DOMAINS) or any(not checks[d] for d in DOMAINS):
        raise ValueError("explicit checks required for every domain")
    scopes = manifest.get('checkScopes', {})
    if not isinstance(scopes, dict):
        raise ValueError('explicit check scopes required')
    for domain in DOMAINS:
        if not isinstance(scopes.get(domain), dict):
            raise ValueError('explicit check scopes required: ' + domain)
        for check in checks[domain]:
            scope = scopes.get(domain, {}).get(check, {})
            if not isinstance(scope, dict) or not all(isinstance(scope.get(k), str) and scope[k].strip() for k in SCOPE_FIELDS):
                raise ValueError('explicit check scope required: ' + domain + '/' + check)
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
            scope = scopes[domain][check]
            matches = indexed.get((domain, check), [])
            accepted, rejected = [], []
            for record in matches:
                reason = None
                if any(record.get(k) != manifest[k] for k in ("snapshotId", "profileId", "socDigest")):
                    reason = "stale"
                elif record.get("scope") != "soc":
                    reason = "local_scope"
                elif any(record.get(k) != scope[k] for k in SCOPE_FIELDS):
                    reason = 'check_scope_mismatch'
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
            rows.append(dict(domain=domain, checkId=check, checkScope={k: scope[k] for k in SCOPE_FIELDS}, status=status,
                             evidenceIds=[r.get("id") for r in accepted], rejected=rejected))
    statuses = {row["status"] for row in rows}
    verdict = "fail" if "fail" in statuses else "pass" if statuses == {"pass"} else "incomplete"
    return dict(snapshotId=manifest["snapshotId"], profileId=manifest["profileId"],
                socDigest=manifest["socDigest"], verdict=verdict, checks=rows,
                independentIdentityAuthenticated=False)


def main():
    """Read a local candidate assessment bundle without changing source evidence."""
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path, help='JSON containing manifest, records and artifactPaths')
    args = parser.parse_args()
    bundle = json.loads(args.bundle.read_text(encoding='utf8'))
    root = args.bundle.resolve().parent
    artifacts = {}
    for ref, relative in bundle['artifactPaths'].items():
        path = (root / relative).resolve()
        if root not in path.parents:
            raise ValueError('artifact outside bundle directory')
        artifacts[ref] = path.read_bytes()
    print(json.dumps(assess(bundle['manifest'], bundle['records'], artifacts), ensure_ascii=False))


if __name__ == '__main__':
    main()
