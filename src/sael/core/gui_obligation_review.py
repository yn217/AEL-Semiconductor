"""Compile human-reviewed GUI issue candidates without inferring acceptance."""
import hashlib
import json
from pathlib import Path

from sael.core.gui_acceptance_gate import validate_obligation
from sael.core.release_gate import identified_human_approval
from sael.project.resources import RESOURCE_ROOT


def compile_review(inventory, sources, decisions):
    """Return reviewed obligations and unresolved candidates, bound to pinned bodies.

    Each decision explicitly splits a candidate into obligations or excludes it
    with a reason. Candidate discovery and semantic equivalence remain separate
    human review duties, so the denominator is always provisional here.
    """
    revisions = {r['specIssueId']: r for r in inventory['sourceRevisions']}
    source_by_number = {s['number']: s for s in sources}
    candidates = {c['candidateId']: c for c in inventory['candidates']}
    if len(candidates) != len(inventory['candidates']):
        raise ValueError('duplicate candidate ID')
    source_lines = {}
    for revision in revisions.values():
        source = source_by_number.get(revision['number'])
        if not source or hashlib.sha256(source['body'].encode('utf-8')).hexdigest() != revision['bodyDigest']:
            raise ValueError('source revision mismatch: ' + revision['specIssueId'])
        source_lines[revision['number']] = source['body'].splitlines()
    for candidate in candidates.values():
        revision = revisions.get(candidate['specIssueId'])
        if not revision or candidate['revisionDigest'] != revision['bodyDigest']:
            raise ValueError('candidate revision mismatch: ' + candidate['candidateId'])
        lines = source_lines[revision['number']]
        line = candidate['sourceLine']
        if not isinstance(line, int) or not 1 <= line <= len(lines) or candidate['sourceText'] not in lines[line - 1]:
            raise ValueError('candidate source mismatch: ' + candidate['candidateId'])

    seen, obligation_ids, obligations, exclusions, links = set(), set(), [], [], []
    for decision in decisions:
        cid = decision.get('candidateId')
        candidate = candidates.get(cid)
        if not candidate or cid in seen:
            raise ValueError('unknown or repeated candidate: ' + str(cid))
        if (not identified_human_approval(decision) or
                decision.get('revisionDigest') != candidate['revisionDigest'] or
                not isinstance(decision.get('reason'), str) or not decision['reason'].strip()):
            raise ValueError('current human review and reason required: ' + cid)
        seen.add(cid)
        disposition = decision.get('disposition')
        items = decision.get('obligations', [])
        if disposition == 'excluded' and not items:
            exclusions.append(dict(candidateId=cid, reason=decision['reason'], reviewerId=decision['reviewerId']))
            continue
        if disposition != 'split' or not isinstance(items, list) or not items:
            raise ValueError('invalid disposition: ' + cid)
        for item in items:
            problems = validate_obligation(item)
            if problems:
                raise ValueError(cid + ': ' + ', '.join(problems))
            oid = item['obligationId']
            if (not isinstance(oid, str) or oid in obligation_ids or
                    item['specIssueId'] != candidate['specIssueId'] or
                    item['specRevision'] != candidate['revisionDigest'] or
                    item['sourceAnchor'] != cid or item['reviewState'] != 'PROPOSED'):
                raise ValueError('invalid obligation binding: ' + cid)
            obligation_ids.add(oid)
            obligations.append(dict(item, candidateId=cid, interpretationReviewer=decision['reviewerId']))
        for link in decision.get('equivalenceLinks', []):
            if not isinstance(link, dict) or not link.get('from') or not link.get('to') or not link.get('reason'):
                raise ValueError('invalid equivalence link: ' + cid)
            links.append(dict(link, reviewerId=decision['reviewerId']))
    for link in links:
        if link['from'] not in obligation_ids or link['to'] not in obligation_ids or link['from'] == link['to']:
            raise ValueError('equivalence link must reference distinct reviewed obligations')
    return dict(provisional=True, executed=False, obligations=obligations, exclusions=exclusions,
                equivalenceLinks=links, pendingCandidateIds=sorted(set(candidates) - seen))


def load_review(decisions_path, root=RESOURCE_ROOT):
    def read(path):
        return json.loads(Path(path).read_text(encoding='utf-8-sig'))
    inventory = read(root / 'tests/contracts/gui-issue-review-candidates.json')
    sources = read(root / 'tests/contracts/gui-issue-sources.json')
    return compile_review(inventory, sources, read(decisions_path))


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('decisions', help='JSON array of explicit human review decisions')
    args = parser.parse_args()
    print(json.dumps(load_review(args.decisions), ensure_ascii=False, indent=2))
