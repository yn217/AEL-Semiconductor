"""docs/88 IP oracle quality checks over local specification vectors.

The catalog remains a review candidate set. Evaluating a supplied local
vector does not execute RTL or approve gold.
"""
from copy import deepcopy
import json
import re

from sael.verification.ip_oracle_contract import LOCAL_VERSION, evaluate_local, scenario_inventory
from sael.verification.ip_oracle_runner import ROOT, SPECS, source_digest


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


def _catalog_vectors():
    document = json.loads((ROOT / "tests/contracts/ip-oracle-local-vectors.json").read_text(encoding="utf8"))
    if document.get("version") != LOCAL_VERSION:
        raise ValueError("unsupported vector version")
    return document["vectors"]


def _local_request(sid, ip, digest, part, observed):
    return dict(caseId=sid, fixtureId=ip, profileId="default", sourceDigest=digest,
                oracleVersion=LOCAL_VERSION, initialState=dict(kind="local", state=part["state"]),
                event=dict(domain="clk", edge=0, phase="post", inputs=part["inputs"], observed=observed))


def evaluate_catalog_vectors(vectors=None):
    """Check manually specified local vectors against the source-pinned oracle.

    Vector expectations are draft controls. A successful comparison does not
    establish independent approval, RTL execution, or unmodeled checkpoints.
    """
    catalog = {row["id"]: row for row in scenario_inventory()}
    if vectors is None:
        vectors = _catalog_vectors()
    if not isinstance(vectors, list):
        raise ValueError("vectors must be a list")
    results, seen = [], set()
    for vector in vectors:
        if not isinstance(vector, dict):
            raise ValueError("vector must be an object")
        sid = vector.get("scenarioId")
        if not isinstance(sid, str) or sid not in catalog or sid in seen:
            raise ValueError("unknown or duplicate scenario")
        seen.add(sid)
        ip = vector.get("ip")
        if ip != catalog[sid]["ip"]:
            raise ValueError("scenario IP mismatch: " + sid)
        if vector.get("sourceDigest") != source_digest(ip):
            results.append(dict(scenarioId=sid, status="unknown", reason="source digest mismatch"))
            continue
        if "state" not in vector or "inputs" not in vector or "expected" not in vector:
            results.append(dict(scenarioId=sid, status="unknown", reason="local transition not modeled",
                                unassessed=vector.get("unassessed", [])))
            continue
        request = _local_request(sid, ip, vector["sourceDigest"], vector, vector["expected"])
        check = evaluate_local(request)
        unassessed = vector.get("unassessed", [])
        additional = []
        for part in vector.get("additionalChecks", []):
            if not isinstance(part, dict) or not all(k in part for k in ("state", "inputs", "expected")):
                raise ValueError("invalid additional check: " + sid)
            extra = _local_request(sid, ip, vector["sourceDigest"], part, part["expected"])
            additional.append(evaluate_local(extra))
        states = {c["status"] for c in [check, *additional]}
        status = "fail" if "fail" in states else "unknown" if "unknown" in states or unassessed else "pass"
        expected_violation = vector.get("expectedEnvironmentViolation") is True
        verified = (bool(check["environmentViolations"]) if expected_violation else
                    all(c["status"] == "pass" for c in [check, *additional]))
        results.append(dict(scenarioId=sid, status=status, localComparison=check,
                            additionalComparisons=additional, unassessed=unassessed, controlVerified=verified))
    return dict(results=results, missingScenarios=sorted(set(catalog) - seen),
                rtlExecution="not_run", independentGold="unapproved", reachability="not_established")


def assess_catalog_observations(scenario_id, observations, *, snapshot_id, profile_id, source_digest_ref):
    """Compare supplied observations with a pinned draft scenario's local checks.

    Observation objects follow the primary check then additionalChecks order.
    This does not execute RTL or establish the provenance of supplied observations.
    """
    def unknown(reason):
        return dict(status="unknown", reason=reason, comparisons=[], rtlExecution="not_run")

    if not snapshot_id or profile_id != "default" or not source_digest_ref:
        return unknown("snapshot, default profile and source digest required")
    matches = [v for v in _catalog_vectors() if v["scenarioId"] == scenario_id]
    if len(matches) != 1:
        return unknown("unknown or duplicate scenario")
    vector = matches[0]
    if vector["sourceDigest"] != source_digest_ref or source_digest(vector["ip"]) != source_digest_ref:
        return unknown("source digest mismatch")
    if not all(k in vector for k in ("state", "inputs", "expected")):
        return unknown("local transition not modeled")
    parts = [vector, *vector.get("additionalChecks", [])]
    if not isinstance(observations, list) or len(observations) != len(parts):
        return unknown("observation count differs from local checks")
    # Establish that the independent draft control agrees with the local rule first.
    control = evaluate_catalog_vectors([vector])["results"][0]
    controls = [control["localComparison"], *control["additionalComparisons"]]
    if any(c["status"] != "pass" for c in controls):
        return unknown("draft control not established")
    comparisons = [evaluate_local(_local_request(scenario_id, vector["ip"], source_digest_ref, part, observed))
                   for part, observed in zip(parts, observations)]
    states = {c["status"] for c in comparisons}
    unassessed = vector.get("unassessed", [])
    status = "fail" if "fail" in states else "unknown" if "unknown" in states or unassessed else "pass"
    return dict(status=status, comparisons=comparisons, unassessed=unassessed, snapshotId=snapshot_id,
                profileId=profile_id, sourceDigest=source_digest_ref, rtlExecution="not_run",
                independentGold="unapproved")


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


def main(argv=None):
    """Read-only command line entry for draft oracle controls and observations."""
    import argparse
    from pathlib import Path
    import sys

    parser = argparse.ArgumentParser(description="Inspect or compare source-pinned IP oracle drafts")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("inventory", help="show candidate catalog and source anchors")
    commands.add_parser("controls", help="check the draft local control vectors")
    assess = commands.add_parser("assess", help="compare supplied observations from a JSON file")
    assess.add_argument("file", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "inventory":
            report, code = quality_inventory(), 0
        elif args.command == "controls":
            report = evaluate_catalog_vectors()
            failed = any(row["status"] == "fail" for row in report["results"])
            code = 1 if failed else 2 if (report["missingScenarios"] or
                any(not row.get("controlVerified") for row in report["results"])) else 0
        else:
            payload = json.loads(args.file.read_text(encoding="utf8"))
            if not isinstance(payload, dict):
                raise ValueError("assessment input must be an object")
            report = assess_catalog_observations(payload.get("scenarioId"), payload.get("observations"),
                snapshot_id=payload.get("snapshotId"), profile_id=payload.get("profileId"),
                source_digest_ref=payload.get("sourceDigest"))
            code = {"pass": 0, "fail": 1}.get(report["status"], 2)
    except (OSError, ValueError, KeyError, TypeError) as error:
        report, code = dict(status="unknown", reason=str(error)), 2
    print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
