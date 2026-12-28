"""Import a structural manifest into the local source identity ledger."""
import argparse
import hashlib
import json
import os
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from source_identity import Conflict, SourceLedger, element, manifest_digest
from source_index import version


def stable_source_hash(path):
    """Hash the actual open file and reject replacement or mutation while reading."""
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        stamp = version(os.fstat(stream.fileno()))
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
        if version(os.fstat(stream.fileno())) != stamp or version(path.stat()) != stamp:
            raise Conflict('source changed while hashing; re-preview')
    return digest.hexdigest()


def parser_binding(manifest):
    """Identify the parser configuration independently of the extracted element text."""
    settings = [manifest.get("parserVersion"), manifest.get("trackedChangeView"),
                manifest.get("parserSettings"), manifest.get("parserConfig"), manifest.get("capabilities")]
    return hashlib.sha256(json.dumps(settings, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def registered_manifest_digest(db, manifest, elements=None):
    """Resolve a legacy digest only when its recorded parser and source agree."""
    elements = structure_elements(manifest) if elements is None else elements
    digest = manifest_digest(elements)
    args = (manifest["documentId"], manifest["revisionId"])
    source_hash = manifest["source"]["hash"]
    row = db.execute("SELECT source_hash FROM revisions WHERE document_id=? AND revision_id=? AND manifest_digest=?",
                     (*args, digest)).fetchone()
    if row and row[0] == source_hash:
        return digest
    default_view = manifest.get("trackedChangeView") in (None, "INSERTIONS_INCLUDED_DELETIONS_EXCLUDED")
    if default_view and not manifest.get("parserSettings") and not manifest.get("parserConfig"):
        legacy = manifest_digest(elements, legacy=True)
        row = db.execute("SELECT source_hash,parser_digest FROM revisions WHERE document_id=? AND revision_id=? "
                         "AND manifest_digest=?", (*args, legacy)).fetchone()
        if row and row[0] == source_hash and row[1] == manifest.get("parserVersion"):
            return legacy
    return digest


def structure_elements(manifest):
    """Translate parser anchors without treating positions as stable identities."""
    by_id = {item['localId']: item for item in manifest['elements']}
    @lru_cache(maxsize=None)
    def context_ref(local):
        item = by_id.get(local)
        if item is None:
            return ['UNRESOLVED_REFERENCE']
        text_hash = hashlib.sha256((item.get('text') or '').encode('utf8')).hexdigest()
        return [item['kind'], text_hash, item.get('imageHash'),
                item.get('target') if item.get('kind') == 'REFERENCE' else None]

    siblings = defaultdict(list)
    for item in manifest['elements']:
        siblings[item.get('parentLocalId')].append(item['localId'])
    neighbors = {}
    for group in siblings.values():
        for i, local in enumerate(group):
            neighbors[local] = (group[i - 1] if i else None, group[i + 1] if i + 1 < len(group) else None)
    result = []
    binding = parser_binding(manifest)
    for item in manifest['elements']:
        local, kind = item['localId'], item['kind']
        text = item.get('text') or ''
        content_hash = item.get('imageHash') if kind == 'FIGURE' else None
        if (kind == 'FIGURE' and not content_hash) or (not text and not content_hash and kind != 'DOCUMENT'):
            # Unidentified non-text anchors must not match across revisions by emptiness.
            seed = [manifest['revisionId'], local, kind]
            content_hash = hashlib.sha256(json.dumps(seed).encode()).hexdigest()
        prev, following = neighbors[local]
        refs = list(item.get('contextRefs') or [])
        parent = by_id.get(item.get('parentLocalId'), {})
        if kind == 'TABLE_CELL' and parent.get('kind') == 'TABLE_ROW':
            refs += parent.get('contextRefs') or []
        context = {}
        media_hash = item.get('imageHash')
        if kind == 'FIGURE' and isinstance(media_hash, str) and re.fullmatch(r'[0-9a-f]{64}', media_hash):
            context['imageHash'] = media_hash
        else:
            media_hash = None
        if kind == 'FIGURE' and text:
            context['figureText'] = hashlib.sha256(text.encode('utf8')).hexdigest()
        if refs:
            context['references'] = [context_ref(ref) for ref in dict.fromkeys(refs)]
        if item.get('targetCandidates'):
            context['targets'] = [context_ref(ref) for ref in item['targetCandidates']]
        for field in ('columnHeader', 'refKind', 'target', 'targetMode', 'alt'):
            if item.get(field) is not None:
                context[field] = item[field]
        span = item.get('span')
        if span is None and ('rowSpan' in item or 'colSpan' in item):
            span = (item.get('rowSpan', 1), item.get('colSpan', 1))
        key = None
        for field in ("stableId", "requirementId", "rowKey"):
            value = item.get(field)
            if value is not None:
                if not isinstance(value, str) or not value.strip():
                    raise Conflict("invalid explicit identity key: " + field)
                key = field + ":" + value.strip()
                break
        record = element(local, kind, text, item['locator'], parent=item.get('parentLocalId'),
                              prev=prev, next=following, key=key, content_hash=content_hash,
                              context=context, span=span)
        record["parser_binding"] = binding
        if media_hash:
            record['media_hash'] = media_hash
        result.append(record)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--old-revision')
    parser.add_argument('--old-manifest-digest')
    parser.add_argument('--commit', action='store_true', help='Persist automatic decisions and pending candidates')
    args = parser.parse_args()
    if bool(args.old_revision) != bool(args.old_manifest_digest):
        parser.error('both old revision and old manifest digest are required together')
    manifest = json.loads(args.manifest.read_text(encoding='utf8'))
    digest = stable_source_hash(args.source)
    if digest != manifest['source']['hash']:
        parser.error('source hash does not match manifest')
    elements = structure_elements(manifest)
    old = (args.old_revision, args.old_manifest_digest) if args.old_revision else None
    store = SourceLedger(args.db)
    try:
        doc = manifest['documentId']
        revision = (manifest['revisionId'], registered_manifest_digest(store.db, manifest, elements))
        if store.revision(doc, *revision):
            print(json.dumps(dict(reused=True, revision=revision)))
            return
        if old is None and store.db.execute(
                'SELECT 1 FROM revisions WHERE document_id=? LIMIT 1', (doc,)).fetchone():
            raise Conflict('existing document requires an explicit old revision and manifest digest')
        preview = store.preview(doc, revision, elements, digest, old)
        if args.commit:
            store.commit(preview, elements, lambda: stable_source_hash(args.source), parser_digest=parser_binding(manifest),
                         actor='source-identity-import')
        print(json.dumps(dict(committed=args.commit, revision=revision, summary=preview['summary'])))
    finally:
        store.close()


if __name__ == '__main__':
    main()
