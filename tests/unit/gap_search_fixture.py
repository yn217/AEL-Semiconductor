"""Synthetic, versioned search evidence for candidate classifier tests."""
def search_manifest(refs, rules=(), scope='s1'):
    anchors = [r['sourceAnchorRef'] for r in rules if r.get('sourceAnchorRef')]
    return {ref: dict(status='complete', version='v1', scopeDigest=scope, contentHash='a' * 64,
                      anchorRefs=anchors + ['priority-anchor']) for ref in refs}
