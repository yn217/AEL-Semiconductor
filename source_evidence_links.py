"""SEC-014 candidate: bidirectional source <-> requirement evidence link checks.

Structural checks only (L1-L4). Link existence, location, quote match, semantic
support and coverage are reported separately; nothing here proves semantic
support or completeness. Field names, roles and states are candidates.
"""

import re
from bisect import bisect_left
from collections import defaultdict

ROLES = ('PRIMARY', 'CONDITION', 'EFFECT', 'EXCEPTION', 'TIMING', 'DEFINITION',
         'CONSTRAINT', 'REFERENCE', 'CONTRADICTS', 'DERIVATION_PREMISE')
SUPPORT_ROLES = frozenset(ROLES) - {'CONTRADICTS'}
CONTEXT = 'CONTEXT'
TEXT_KINDS = frozenset({'TEXT_SPAN'})
DISPOSITIONS = ('NO_REQUIREMENT_CANDIDATE', 'OUT_OF_SCOPE_CANDIDATE', 'UNDETERMINED',
                'UNANALYZED', 'CONFLICT')
_WS = re.compile(r'\s+')


def normalize(text):
    """Whitespace-only normalization; never touches negation, digits, units or operators."""
    return _WS.sub(' ', text).strip()


def find_occurrences(text, quote):
    out, i = [], text.find(quote) if quote else -1
    while i >= 0:
        out.append((i, i + len(quote)))
        i = text.find(quote, i + 1)
    return out


def _has_second_occurrence(text, quote):
    i = text.find(quote) if quote else -1
    return i >= 0 and text.find(quote, i + 1) >= 0


def _quote_status(span, quote):
    if span == quote:
        return 'EXACT'
    ns, nq = normalize(span), normalize(quote)
    if ns and ns == nq:
        return 'NORMALIZED'
    if ns and nq and (ns in nq or nq in ns):
        return 'PARTIAL'
    return 'MISMATCH'


def inspect_link(link, manifest, requirements, current_revisions=None):
    """Return diagnostics and computed statuses for one link; input statuses are not trusted."""
    diags, loc, quote = [], 'PENDING', 'UNKNOWN'
    ambiguous = []
    req = requirements.get(link.get('requirementDraftId'))
    if req is None:
        diags.append('L1_REQUIREMENT_MISSING')
    else:
        if link.get('requirementRevision') != req.get('revision'):
            diags.append('L1_REQUIREMENT_REVISION_MISMATCH')
        if link.get('fieldPath') not in req.get('fields', {}):
            diags.append('L1_FIELD_MISSING')
    role = link.get('role')
    if role not in ROLES and role != CONTEXT:
        diags.append('L1_ROLE_UNKNOWN')
    doc = manifest.get('documents', {}).get(link.get('documentRevisionId'))
    locator = link.get('locator') or {}
    if doc is None:
        diags.append('L2_REVISION_UNKNOWN')
        loc = 'UNRESOLVED' if link.get('external') else 'INVALID'
    elif doc.get('digest') != link.get('sourceDigest'):
        diags.append('L2_DIGEST_MISMATCH')
        loc = 'INVALID'
    elif doc.get('sourceId') != link.get('sourceId') or \
            link.get('occurrenceId') not in doc.get('occurrences', ()):
        diags.append('L1_SOURCE_OR_OCCURRENCE_MISSING')
        loc = 'INVALID'
    elif current_revisions and current_revisions.get(link['sourceId']) not in (None, link['documentRevisionId']):
        diags.append('L2_REVISION_SUPERSEDED')
        loc = 'STALE'
    elif locator.get('kind') not in TEXT_KINDS:
        # Page/bbox, table cell, figure region etc. need a kind-specific checker; no guessing.
        diags.append('L3_LOCATOR_KIND_UNCHECKED')
        loc, quote = 'UNRESOLVED', 'NOT_TEXT'
    else:
        text = doc.get('text', '')
        s, e = locator.get('start'), locator.get('end')
        if (locator.get('offsetUnit') != 'UNICODE_CODE_POINT' or type(s) is not int
                or type(e) is not int or not 0 <= s < e <= len(text)):
            diags.append('L3_LOCATOR_OUT_OF_RANGE')
            loc = 'INVALID'
        else:
            loc = 'VERIFIED'
            quote = _quote_status(text[s:e], link.get('quote', ''))
            if quote == 'MISMATCH':
                diags.append('L4_QUOTE_MISMATCH')
                ambiguous = find_occurrences(text, link.get('quote', ''))
            elif _has_second_occurrence(text, link.get('quote', '')):
                diags.append('L4_QUOTE_AMBIGUOUS_OCCURRENCES')
    review = link.get('reviewStatus', 'PENDING')
    if review == 'APPROVED' and (link.get('proposedBy') == 'AI' and not link.get('approvedBy')):
        review = 'PENDING'
        diags.append('REVIEW_APPROVAL_NOT_HUMAN')
    if review == 'APPROVED' and loc != 'VERIFIED':
        review = 'STALE' if loc == 'STALE' else 'PENDING'
        diags.append('REVIEW_APPROVAL_DROPPED')
    return dict(linkId=link.get('linkId'), locationStatus=loc, quoteStatus=quote,
                semanticStatus=link.get('semanticStatus', 'PENDING'), reviewStatus=review,
                diagnostics=diags, quoteCandidates=ambiguous)


def _is_valid_support(link, res):
    return (link.get('role') in SUPPORT_ROLES and res['locationStatus'] == 'VERIFIED'
            and not any(d.startswith('L1_') for d in res['diagnostics'])
            and res['quoteStatus'] in ('EXACT', 'NORMALIZED'))


def _dedupe_key(link):
    loc = link.get('locator') or {}
    return (link.get('requirementDraftId'), link.get('requirementRevision'), link.get('fieldPath'),
            link.get('documentRevisionId'), link.get('occurrenceId'), loc.get('kind'),
            loc.get('start'), loc.get('end'), link.get('role'))


def _union_length(ranges):
    total, cur_s, cur_e = 0, None, None
    for s, e in sorted(ranges):
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += cur_e - cur_s
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    return total + (cur_e - cur_s if cur_e is not None else 0)


def build_ledger(links, manifest, requirements, sections, current_revisions=None,
                 denominator_provisional=False):
    """Index links both ways and compute unmapped sections / under-evidenced fields."""
    results, seen, duplicates = {}, {}, []
    by_field, by_section = defaultdict(list), defaultdict(list)
    for link in links:
        res = inspect_link(link, manifest, requirements, current_revisions)
        key = _dedupe_key(link)
        if key in seen:
            res['diagnostics'].append('DUPLICATE_LINK')
            duplicates.append(link.get('linkId'))
        else:
            seen[key] = link.get('linkId')
        res['counted'] = key not in seen or seen[key] == link.get('linkId')
        results[link.get('linkId')] = res

    valid = [l for l in links if results[l['linkId']]['counted'] and _is_valid_support(l, results[l['linkId']])]
    contradicts = [l for l in links if l.get('role') == 'CONTRADICTS'
                   and results[l['linkId']]['locationStatus'] == 'VERIFIED']
    for l in valid + contradicts:
        by_field[(l['requirementDraftId'], l['fieldPath'])].append(l['linkId'])

    link_by_id = {l['linkId']: l for l in links}
    index = defaultdict(list)
    for l in valid + contradicts:
        if l['locator'].get('kind') in TEXT_KINDS:
            index[(l['documentRevisionId'], l['occurrenceId'])].append(l)
    starts, maxend = {}, {}
    for k, ls in index.items():
        ls.sort(key=lambda l: l['locator']['start'])
        starts[k] = [l['locator']['start'] for l in ls]
        m, run = 0, []
        for l in ls:
            m = max(m, l['locator']['end'])
            run.append(m)
        maxend[k] = run
    section_rows = []
    for sec in sections:
        hits, spans, conflict = [], [], False
        k = (sec['documentRevisionId'], sec['occurrenceId'])
        ls = index.get(k, [])
        i = bisect_left(starts.get(k, []), sec['end'])
        cand = []
        while i > 0 and maxend[k][i - 1] > sec['start']:
            i -= 1
            if ls[i]['locator']['end'] > sec['start']:
                cand.append(ls[i])
        for l in reversed(cand):
            loc = l['locator']
            hits.append(l['linkId'])
            if l['role'] == 'CONTRADICTS':
                conflict = True
            else:
                spans.append((max(loc['start'], sec['start']), min(loc['end'], sec['end'])))
        by_section[sec['sectionId']] = hits
        covered = _union_length(spans)
        length = sec['end'] - sec['start']
        if conflict:
            status = 'CONFLICT'
        elif spans:
            status = 'EXTRACTED'
        else:
            status = sec.get('disposition') or 'UNMAPPED'
        section_rows.append(dict(sectionId=sec['sectionId'], status=status, linkIds=hits,
                                 coveredCodePoints=covered, length=length))

    field_rows = []
    for rid, req in requirements.items():
        for path, spec in req.get('fields', {}).items():
            ids = by_field.get((rid, path), [])
            support = [i for i in ids if link_by_id[i]['role'] != 'CONTRADICTS']
            contra = [i for i in ids if link_by_id[i]['role'] == 'CONTRADICTS']
            origin = spec.get('origin', 'EXPLICIT')
            if contra:
                status = 'CONTRADICTORY_EVIDENCE'
            elif support:
                status = 'EVIDENCED'
            elif spec.get('absent') or spec.get('unspecified'):
                status = 'NOT_APPLICABLE'
            elif origin == 'INFERRED':
                status = 'INFERENCE_PREMISE_MISSING'
            else:
                status = 'NO_EVIDENCE'
            field_rows.append(dict(requirementDraftId=rid, fieldPath=path, origin=origin,
                                   status=status, supportLinkIds=support, contradictLinkIds=contra))
    needing = [f for f in field_rows if f['status'] != 'NOT_APPLICABLE']
    approvable = {rid: all(f['status'] == 'EVIDENCED' for f in needing if f['requirementDraftId'] == rid
                           and f['origin'] == 'EXPLICIT') for rid in requirements}

    def rate(n, d):
        return None if d == 0 else n / d

    all_res = [r for r in results.values() if r['counted']]
    text_res = [r for r in all_res if r['quoteStatus'] != 'NOT_TEXT']
    metrics = dict(
        sectionMappingRate=rate(sum(r['status'] == 'EXTRACTED' for r in section_rows), len(section_rows)),
        fieldEvidenceRate=rate(sum(f['status'] == 'EVIDENCED' for f in needing), len(needing)),
        locationVerifiedRate=rate(sum(r['locationStatus'] == 'VERIFIED' for r in all_res), len(all_res)),
        quoteMatchRate=rate(sum(r['quoteStatus'] in ('EXACT', 'NORMALIZED') for r in text_res), len(text_res)),
        semanticReviewRate=rate(sum(r['semanticStatus'] in ('SUPPORTED', 'PARTIALLY_SUPPORTED', 'CONTRADICTED')
                                    for r in all_res), len(all_res)),
        characterCoverage=rate(sum(r['coveredCodePoints'] for r in section_rows),
                               sum(r['length'] for r in section_rows)),
        denominatorProvisional=denominator_provisional,
        note='Rates are separate; 100% linked does not guarantee zero extraction misses.')
    return dict(
        linkResults=results, duplicates=duplicates, fieldsBySource=dict(by_section),
        sourceToRequirements={sid: sorted({(link_by_id[i]['requirementDraftId'], link_by_id[i]['fieldPath'])
                                           for i in ids}) for sid, ids in by_section.items()},
        requirementToSources={f'{rid}{path}': ids for (rid, path), ids in by_field.items()},
        sections=section_rows, fields=field_rows, approvable=approvable,
        unmappedSections=[r['sectionId'] for r in section_rows if r['status'] == 'UNMAPPED'],
        metrics=metrics)


def mark_stale(links, source_id, new_revision_id):
    """Links to a superseded revision become STALE candidates; approvals are not inherited."""
    out = []
    for l in links:
        if l.get('sourceId') == source_id and l.get('documentRevisionId') != new_revision_id:
            l = dict(l, locationStatus='STALE', reviewStatus='STALE')
        out.append(l)
    return out
