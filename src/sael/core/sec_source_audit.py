"""Inspect the registered SEC source chain without changing sources or ledgers."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3

import document_source
import extraction_perspectives as perspectives
import ip_perspective_packs as ip_packs
import model_loader
import requirement_atoms
import requirement_origin
import source_coverage_build
import source_coverage_ledger as coverage
import spec_inventory


def inspect(root, structures_dir, identity_db, candidates=(), results=(), scope_id="SEC-AUDIT",
            drafts=(), groups=(), ip_scopes=()):
    root = Path(root).resolve()
    inventory = spec_inventory.read_inventory_manifest(root)
    if inventory is None:
        return {"state": "unknown", "diagnostics": ["INVENTORY_MISSING"]}
    structures_dir = model_loader.safe_path(root, str(structures_dir))
    identity_db = model_loader.safe_path(root, str(identity_db))
    structures, identities, texts, digests, revisions, diagnostics, checkpoints = {}, {}, {}, {}, {}, [], []
    if not identity_db.is_file():
        diagnostics.append("IDENTITY_LEDGER_MISSING")
        db = None
    else:
        db = sqlite3.connect(identity_db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        for doc in inventory["documents"]:
            did = doc["documentId"]
            try:
                source = model_loader.safe_path(root, doc["relativePath"])
                current = document_source.file_hash(source)
                source_ok = current == doc.get("sha256")
            except (OSError, ValueError):
                source_ok = False
            if not source_ok:
                diagnostics.append("SOURCE_MISSING_OR_CHANGED:" + did)
            check = (spec_inventory.verify_units(doc, doc.get("units", []))
                     if type(doc.get("expectedUnitCount")) is int else None)
            pending = [u for u in doc.get("units", []) if u.get("status") not in spec_inventory.DONE_UNIT]
            checkpoints.append(dict(documentId=did, verification=check, unresolvedUnits=len(pending),
                                    sourceCurrent=source_ok, status=doc.get("status")))
            digest = doc.get("sha256")
            if not source_ok or not isinstance(digest, str) or len(digest) != 64:
                continue
            from sael.core.document_structure import existing_manifest_path
            path = existing_manifest_path(structures_dir, did, doc.get("revisionId"), digest)
            try:
                path = model_loader.safe_path(root, str(path.relative_to(root)))
                structure = json.loads(path.read_text(encoding="utf8"))
                if (structure.get("documentId") != did or structure.get("revisionId") != doc.get("revisionId")
                        or structure.get("source", {}).get("hash") != digest):
                    raise ValueError("stale structure")
                structures[did] = structure
                identities[did] = source_coverage_build.identity_map(db, doc, structure) if db else {}
                for element in structure.get("elements", []):
                    ident = identities[did].get(element["localId"], {})
                    occurrence = ident.get("occurrenceId")
                    if occurrence:
                        text = element.get("text") or ""
                        texts[occurrence] = text
                        digests[occurrence] = hashlib.sha256(text.encode("utf8")).hexdigest()
                        revisions[occurrence] = doc["revisionId"]
            except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
                diagnostics.append("STRUCTURE_OR_IDENTITY_UNAVAILABLE:" + did + ":" + type(exc).__name__)
    finally:
        if db:
            db.close()
    scope = source_coverage_build.build(inventory, structures, identities, scope_id=scope_id,
                project=inventory["projectId"], snapshot=inventory["snapshotId"], profile=inventory["profileId"])
    library = perspectives.common_library()
    checked = perspectives.check_results(scope_id, scope["entries"], library, results,
                                        input_digests=digests, source_texts=texts, include_missing=False)
    summary = perspectives.summarize(scope_id, scope["entries"], library, checked,
                                     provisional=True)
    # Keep all source-side obligations visible even when extraction produced no rows.
    by_id = {c.get("candidateId"): c for c in candidates if isinstance(c, dict)}
    counts = {}
    for c in candidates:
        if isinstance(c, dict):
            cid = c.get("candidateId")
            counts[cid] = counts.get(cid, 0) + 1
    candidate_checks = []
    for candidate in candidates:
        issues = requirement_origin.candidate_issues(candidate, by_id)
        if isinstance(candidate, dict):
            if counts.get(candidate.get("candidateId"), 0) > 1:
                issues.append("duplicate_candidate_id")
            candidate_scope = candidate.get("scope")
            if not isinstance(candidate_scope, dict) or candidate_scope.get("profile") != inventory["profileId"]:
                issues.append("profile_mismatch")
            for evidence in candidate.get("sourceEvidence") or []:
                if not isinstance(evidence, dict):
                    continue
                occurrence = evidence.get("occurrenceId")
                quote = evidence.get("quote")
                if occurrence not in texts or not isinstance(quote, str) or not quote or quote not in texts[occurrence]:
                    issues.append("source_quote_unverified")
                if occurrence not in revisions or evidence.get("revisionId") != revisions.get(occurrence):
                    issues.append("source_revision_unverified")
            use = requirement_origin.use_issues(candidate, "formal_spec", by_id)
            if issues:
                use = list(dict.fromkeys([*use, "source_evidence_unverified"]))
        else:
            use = ["invalid_candidate"]
        candidate_checks.append(dict(candidateId=candidate.get("candidateId") if isinstance(candidate, dict) else None,
                                     issues=sorted(set(issues)), formalUseBlockers=use))
    atom_checks = [dict(draftId=d.get("draftId") if isinstance(d, dict) else None,
                        findings=requirement_atoms.validate_draft(d)) for d in drafts]
    group_checks = [dict(groupId=g.get("groupId"), findings=requirement_atoms.check_group(
        g, [d for d in drafts if isinstance(d, dict) and d.get("groupId") == g.get("groupId")]))
                    for g in groups]
    packs = ip_packs.load_packs()
    valid_scopes = [s for s in ip_scopes if isinstance(s, dict) and isinstance(s.get("scopeId"), str)
                    and isinstance(s.get("occurrences"), list)
                    and all(isinstance(o, str) for o in s["occurrences"])]
    if len(valid_scopes) != len(ip_scopes):
        diagnostics.append("IP_SCOPE_INVALID")
    ip_scopes = valid_scopes
    ip_issues = ip_packs.scope_issues(ip_scopes, packs)
    for ip_scope in ip_scopes:
        if any(o not in texts for o in ip_scope["occurrences"]):
            ip_issues.append(dict(scopeId=ip_scope["scopeId"], issue="unknown_occurrence"))
    return dict(state="provisional", inventoryId=inventory["inventoryId"], snapshotId=inventory["snapshotId"],
                profileId=inventory["profileId"], diagnostics=diagnostics, checkpoints=checkpoints,
                sourceCoverage=coverage.aggregate(scope), remaining=coverage.find_unprocessed(scope),
                perspectiveCoverage=summary, resultDiagnostics={k: len(checked[k]) for k in
                    ("duplicates", "unknown", "stale", "invalid")}, candidates=candidate_checks,
                atomicDrafts=atom_checks, decompositionGroups=group_checks,
                ipScopes=dict(issues=ip_issues, obligations=ip_packs.obligation_count(
                    ip_scopes, packs, list(library["perspectives"]))),
                semanticCoverageProven=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--structures", required=True, help="project-relative structure directory")
    parser.add_argument("--identities", required=True, help="project-relative source identity database")
    parser.add_argument("--candidates", help="project-relative JSON candidate array")
    parser.add_argument("--results", help="project-relative JSON perspective result array")
    parser.add_argument("--drafts", help="project-relative JSON atomic draft array")
    parser.add_argument("--groups", help="project-relative JSON decomposition group array")
    parser.add_argument("--ip-scopes", help="project-relative JSON IP scope array")
    args = parser.parse_args()
    root = args.project.resolve()
    def array(name):
        if not name:
            return []
        data = json.loads(model_loader.safe_path(root, name).read_text(encoding="utf8"))
        if not isinstance(data, list):
            raise ValueError("expected a JSON array")
        return data
    report = inspect(root, args.structures, args.identities, array(args.candidates), array(args.results),
                     drafts=array(args.drafts), groups=array(args.groups), ip_scopes=array(args.ip_scopes))
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
