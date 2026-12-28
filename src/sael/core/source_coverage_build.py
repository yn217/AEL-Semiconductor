"""Build provisional source-side coverage scopes from inventory and structure manifests."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3

import source_coverage_ledger as ledger

CONTAINERS = {'DOCUMENT', 'TABLE', 'TABLE_ROW'}


def identity_map(db, document, structure):
    from source_identity_import import registered_manifest_digest
    digest = registered_manifest_digest(db, structure)
    rows = db.execute(
        'SELECT manifest_digest FROM revisions WHERE document_id=? AND revision_id=? AND source_hash=? AND manifest_digest=?',
        (document['documentId'], document.get('revisionId'), document.get('sha256'), digest)).fetchall()
    if len(rows) != 1:
        return {}
    return {local: dict(occurrenceId=occ, sourceId=source) for local, occ, source in db.execute(
        'SELECT local_id, occurrence_id, source_id FROM occurrences '
        'WHERE document_id=? AND revision_id=? AND manifest_digest=?',
        (document['documentId'], document['revisionId'], rows[0][0])) if source}


def build(inventory, structures, identities, *, scope_id, project, snapshot, profile):
    """Keep unresolved physical units visible. Identity maps must come from the source ledger."""
    for key, requested in (('projectId', project), ('snapshotId', snapshot), ('profileId', profile)):
        if inventory.get(key) is not None and inventory[key] != requested:
            raise ValueError('inventory scope mismatch: ' + key)
    docs, units, entries, issues = [], [], [], []
    for diagnostic in inventory.get('discovery', []):
        issues.append(dict(reason='INVENTORY_DISCOVERY_INCOMPLETE', diagnostic=diagnostic))
    unresolved = inventory.get('unresolvedReferences', [])
    unresolved_by_doc = {}
    for reference in unresolved:
        unresolved_by_doc.setdefault(reference.get('fromDocumentId'), []).append(reference)
    if unresolved:
        issues.append(dict(reason='UNRESOLVED_REFERENCES', references=unresolved))
    for doc in inventory['documents']:
        did = doc['documentId']
        status = doc.get('status')
        registered = bool(doc.get('sha256')) and status in ('REGISTERED', 'IMPORTED', 'PARTIAL', 'CANCELLED', 'IMPORTING')
        registration = 'REGISTERED' if registered else 'UNSUPPORTED' if status == 'UNSUPPORTED' else 'BLOCKED'
        docs.append(dict(sourceId=did, registration=registration, revisionId=doc.get('revisionId'), sha256=doc.get('sha256'),
                         relativePath=doc['relativePath'], expectedUnitCount=doc.get('expectedUnitCount'),
                         unresolvedReferences=unresolved_by_doc.get(did, [])))
        structure = structures.get(did)
        valid = bool(structure and registered and structure.get('documentId') == did
                     and structure.get('revisionId') == doc.get('revisionId')
                     and structure.get('source', {}).get('hash') == doc.get('sha256'))
        fmt = doc.get('format')
        if not valid:
            issues.append(dict(documentId=did, reason='STRUCTURE_MISSING_OR_STALE'))
        expected = []
        if fmt == 'pdf':
            expected = list(range(1, (doc.get('expectedUnitCount') or 0) + 1))
        elif fmt == 'docx' and valid:
            expected = structure.get('expectedUnits', [])
            if len(expected) != doc.get('expectedUnitCount'):
                issues.append(dict(documentId=did, reason='STRUCTURE_UNIT_COUNT_REQUIRES_RECONCILIATION'))
        elif fmt == 'md':
            expected = list(range(1, (doc.get('expectedUnitCount') or 0) + 1))
        if not expected and registered:
            issues.append(dict(documentId=did, reason='UNIT_SET_UNKNOWN'))
        grouped = {str(u): [] for u in expected}
        unknown_regions = {str(u): [] for u in expected}
        containers = {str(u): [] for u in expected}
        unknown = set()
        chapters = {}
        if valid:
            from spec_inventory import MD_BLOCK_LINES
            by_local = {e['localId']: e for e in structure.get('elements', [])}
            def chapter_for(local):
                trail, seen = [], set()
                while local and local not in chapters and local not in seen:
                    seen.add(local)
                    item = by_local.get(local)
                    if not item:
                        break
                    if item['kind'] == 'SECTION':
                        ident = identities.get(did, {}).get(local, {})
                        chapters[local] = ident.get('sourceId') or did + ':' + local
                        break
                    trail.append(local)
                    local = item.get('parentLocalId')
                chapter = chapters.get(local)
                for key in trail:
                    chapters[key] = chapter
                return chapter
            for e in structure.get('elements', []):
                if e['kind'] == 'DOCUMENT':
                    continue
                loc = e['locator']
                if fmt == 'pdf':
                    unit = str(loc.get('page'))
                elif fmt == 'docx':
                    unit = '/'.join(loc.get('path', '').split('/')[:2]) if loc.get('part') == 'word/document.xml' else None
                elif fmt == 'md':
                    line = loc.get('startLine')
                    unit = str((line - 1) // MD_BLOCK_LINES + 1) if type(line) is int and line > 0 else None
                else:
                    unit = None
                if unit not in grouped:
                    if e['kind'] in CONTAINERS or (e['kind'] == 'SECTION' and not e.get('text')):
                        continue
                    issues.append(dict(documentId=did, reason='ELEMENT_OUTSIDE_UNIT_SET', localId=e['localId']))
                    continue
                ident = identities.get(did, {}).get(e['localId'])
                if e['kind'] in CONTAINERS or (e['kind'] == 'SECTION' and not e.get('text')):
                    if ident and ident.get('occurrenceId') and ident.get('sourceId'):
                        containers[unit].append(dict(id=ident['occurrenceId'], elementId=ident['sourceId'],
                                                     kind=e['kind'], locator=loc))
                    continue
                if e['kind'] == 'UNKNOWN_REGION' or not ident or not ident.get('sourceId') or not ident.get('occurrenceId'):
                    unknown.add(unit)
                    unknown_regions[unit].append(dict(localId=e['localId'], locator=loc,
                        reason=e.get('reason') or ('UNKNOWN_REGION' if e['kind'] == 'UNKNOWN_REGION' else 'IDENTITY_UNRESOLVED')))
                    continue
                grouped[unit].append((e, ident))
            for u in structure.get('coverage', {}).get('missingUnits', []):
                unknown.add(str(u))
            if any(structure.get('coverage', {}).get(k) for k in ('uncoveredLines', 'multiplyCoveredLines', 'outOfRangeUnits')):
                issues.append(dict(documentId=did, reason='STRUCTURE_COVERAGE_ERRORS'))
        for u in expected:
            key = str(u)
            ref = did + ':' + key
            complete = valid and key not in unknown and structure.get('status') == 'DECOMPOSED'
            rows = grouped[key]
            units.append(dict(unitRef=ref, sourceId=did, kind={'pdf': 'pdf-page', 'docx': 'docx-structure',
                'md': 'markdown-range'}.get(fmt, 'unknown'), decomposition='COMPLETE' if complete else 'PARTIAL',
                elementCount=len(rows) if complete else None, unknownRegions=unknown_regions[key],
                displayElements=containers[key]))
            for e, ident in rows:
                chapter = chapter_for(e['localId'])
                entries.append(dict(entryId=ident['occurrenceId'], sourceId=did, unitRef=ref,
                    elementId=ident['sourceId'], occurrenceId=ident['occurrenceId'], kind=e['kind'], locator=e['locator'],
                    **({'chapter': chapter} if chapter else {}),
                    **({'ip': doc['ipId']} if doc.get('ipId') else {}),
                    processingRole='PRIMARY', processingState='PENDING', disposition='UNKNOWN', reviewState='PENDING'))
    scope = dict(coverageScopeId=scope_id, projectId=project, snapshotId=snapshot, profileId=profile,
                 inventoryDigest=ledger._digest([docs, inventory.get('discovery', []),
                                                 inventory.get('referenceDocuments', []), unresolved]), decompositionDigest=ledger._digest(
                     [structures, identities]), policyVersion='source-leaves-1', denominatorState='PROVISIONAL',
                 denominatorIssues=issues, documents=docs, units=units, entries=entries)
    return ledger.validate_scope(scope)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inventory', type=Path, required=True)
    p.add_argument('--structures', type=Path, required=True, help='Directory containing manifest-<hash prefix>.json')
    p.add_argument('--identity-db', type=Path, required=True)
    p.add_argument('--output', type=Path, help='Write UTF-8 scope JSON to this file')
    for name in ('scope-id', 'project', 'snapshot', 'profile'):
        p.add_argument('--' + name, required=True)
    args = p.parse_args()
    inventory = json.loads(args.inventory.read_text(encoding='utf8'))
    structures, identities = {}, {}
    db = sqlite3.connect(args.identity_db.resolve().as_uri() + '?mode=ro', uri=True)
    try:
        for doc in inventory['documents']:
            digest = doc.get('sha256')
            if not digest:
                continue
            from sael.core.document_structure import existing_manifest_path
            path = existing_manifest_path(args.structures, doc['documentId'], doc.get('revisionId'), digest)
            if path.is_file():
                structures[doc['documentId']] = json.loads(path.read_text(encoding='utf8'))
            if doc['documentId'] in structures:
                identities[doc['documentId']] = identity_map(db, doc, structures[doc['documentId']])
    finally:
        db.close()
    result = build(inventory, structures, identities, scope_id=args.scope_id, project=args.project,
                   snapshot=args.snapshot, profile=args.profile)
    if args.output:
        with args.output.open('x', encoding='utf8') as stream:
            json.dump(result, stream, ensure_ascii=False)
    else:
        print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
