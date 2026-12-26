"""Import a structural manifest into the local source identity ledger."""
import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from source_identity import Conflict, SourceLedger, element, manifest_digest


def structure_elements(manifest):
    """Translate parser anchors without treating positions as stable identities."""
    siblings = defaultdict(list)
    for item in manifest['elements']:
        siblings[item.get('parentLocalId')].append(item['localId'])
    neighbors = {}
    for group in siblings.values():
        for i, local in enumerate(group):
            neighbors[local] = (group[i - 1] if i else None, group[i + 1] if i + 1 < len(group) else None)
    result = []
    for item in manifest['elements']:
        local, kind = item['localId'], item['kind']
        text = item.get('text') or ''
        content_hash = item.get('imageHash') if kind == 'FIGURE' else None
        if not text and not content_hash and kind != 'DOCUMENT':
            # Unidentified non-text anchors must not match across revisions by emptiness.
            seed = [manifest['revisionId'], local, kind]
            content_hash = hashlib.sha256(json.dumps(seed).encode()).hexdigest()
        prev, following = neighbors[local]
        result.append(element(local, kind, text, item['locator'], parent=item.get('parentLocalId'),
                              prev=prev, next=following, content_hash=content_hash,
                              span=item.get('span')))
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
    digest = hashlib.sha256()
    with args.source.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    if digest.hexdigest() != manifest['source']['hash']:
        parser.error('source hash does not match manifest')
    elements = structure_elements(manifest)
    revision = (manifest['revisionId'], manifest_digest(elements))
    old = (args.old_revision, args.old_manifest_digest) if args.old_revision else None
    store = SourceLedger(args.db)
    try:
        doc = manifest['documentId']
        if store.revision(doc, *revision):
            print(json.dumps(dict(reused=True, revision=revision)))
            return
        if old is None and store.db.execute(
                'SELECT 1 FROM revisions WHERE document_id=? LIMIT 1', (doc,)).fetchone():
            raise Conflict('existing document requires an explicit old revision and manifest digest')
        preview = store.preview(doc, revision, elements, digest.hexdigest(), old)
        if args.commit:
            store.commit(preview, elements, digest.hexdigest(), parser_digest=manifest['parserVersion'],
                         actor='source-identity-import')
        print(json.dumps(dict(committed=args.commit, revision=revision, summary=preview['summary'])))
    finally:
        store.close()


if __name__ == '__main__':
    main()
