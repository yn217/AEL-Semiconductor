"""Candidate navigation data for docs/43 findings, using explicit trace records."""
from collections import defaultdict


def build_navigation(rule_requirements, records, *, profile, snapshot):
    """Build reversible links for one supplied snapshot and profile.

    The rule-to-requirement association is supplied by the caller for review.
    Missing records stay unresolved. No paths or line spans are fabricated.
    """
    if not profile or not snapshot:
        return dict(status='unknown', forward={}, reverse={})
    by_id = {}
    for record in records:
        rid = record['id']
        if rid in by_id:
            raise ValueError('duplicate record id: ' + rid)
        by_id[rid] = record
    forward, reverse = {}, defaultdict(set)
    pattern_forward, pattern_reverse = {}, defaultdict(set)

    def in_profile(record):
        profiles = record.get('profiles', record.get('scope', record.get('applicability', {}).get('profiles')))
        return (profiles is not None and profile in profiles
                and record.get('snapshotId', snapshot) == snapshot)

    for rule, req_id in rule_requirements.items():
        req = by_id.get(req_id)
        links = set()
        if req and req.get('kind') == 'Requirement' and in_profile(req):
            links.update(a for a in req.get('sourceAnchors', []) if by_id.get(a, {}).get('kind') == 'Anchor')
            patterns = {r['id'] for r in by_id.values() if r.get('kind') == 'VerificationPattern'
                        and in_profile(r) and req_id in r.get('requirements', [])}
            pattern_forward[rule] = sorted(patterns)
            for pattern_id in patterns:
                pattern_reverse[pattern_id].add(rule)
            for trace in by_id.values():
                if trace.get('kind') != 'Trace' or not in_profile(trace):
                    continue
                src, dst = trace.get('from', {}).get('id'), trace.get('to', {}).get('id')
                if src != req_id and src not in patterns:
                    continue
                artifact = by_id.get(dst, {})
                if artifact.get('kind') != 'Artifact' or not in_profile(artifact):
                    continue
                for link in trace.get('anchors', []):
                    anchor = by_id.get(link.get('anchorId'), {})
                    if anchor.get('kind') == 'Anchor' and anchor.get('artifact') == dst:
                        links.add(anchor['id'])
        pattern_forward.setdefault(rule, [])
        forward[rule] = sorted(links)
        for anchor_id in links:
            reverse[anchor_id].add(rule)
    return dict(status='candidate', profile=profile, snapshot=snapshot, forward=forward,
                patternForward=pattern_forward, patternReverse={p: sorted(r) for p, r in pattern_reverse.items()},
                reverse={a: sorted(rules) for a, rules in reverse.items()})
