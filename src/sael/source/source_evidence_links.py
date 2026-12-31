"""SEC-014 candidate: bidirectional source <-> requirement evidence link checks.

Structural checks only (L1-L4). Link existence, location, quote match, semantic
support and coverage are reported separately; nothing here proves semantic
support or completeness. Field names, roles and states are candidates.
"""

import re
import json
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


def _locator(link):
    value = link.get('locator')
    return value if isinstance(value, dict) else {}


def normalize(text):
    """Whitespace-only normalization; never touches negation, digits, units or operators."""
    return _WS.sub(' ', text).strip()


def find_occurrences(text, quote, limit=None):
    out, i = [], text.find(quote) if quote else -1
    while i >= 0 and (limit is None or len(out) < limit):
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


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float('inf')


def _bbox_diags(locator, width, height, system):
    box = locator.get('bbox')
    if locator.get('coordinateSystem') != system:
        return ['L3_COORDINATE_SYSTEM_MISMATCH']
    if not (isinstance(box, (list, tuple)) and len(box) == 4 and all(_num(v) for v in box)):
        return ['L3_BBOX_MALFORMED']
    x0, y0, x1, y1 = box
    if not (x0 < x1 and y0 < y1):
        return ['L3_BBOX_MALFORMED']
    if x0 < 0 or y0 < 0 or x1 > width or y1 > height:
        return ['L3_BBOX_OUT_OF_RANGE']
    return []


def _check_pdf_bbox(locator, doc):
    pages = doc.get('pages')
    if not pages:
        return ['L3_LOCATOR_KIND_UNCHECKED'], 'UNRESOLVED', None
    page = pages.get(locator.get('page'))
    if page is None or isinstance(locator.get('page'), bool):
        return ['L3_PAGE_MISSING'], 'INVALID', None
    d = _bbox_diags(locator, page['width'], page['height'], page.get('coordinateSystem'))
    return d, 'INVALID' if d else 'VERIFIED', dict(page=locator.get('page'), bbox=locator.get('bbox'),
                                                   coordinateSystem=locator.get('coordinateSystem'))


def _check_figure_region(locator, doc):
    assets = doc.get('assets')
    if not assets:
        return ['L3_LOCATOR_KIND_UNCHECKED'], 'UNRESOLVED', None
    asset = assets.get(locator.get('assetId'))
    if asset is None:
        return ['L3_ASSET_MISSING'], 'INVALID', None
    if asset.get('digest') != locator.get('assetDigest'):
        return ['L2_ASSET_DIGEST_MISMATCH'], 'INVALID', None
    d = _bbox_diags(locator, asset['width'], asset['height'], asset.get('coordinateSystem'))
    return d, 'INVALID' if d else 'VERIFIED', dict(assetId=locator.get('assetId'), assetDigest=locator.get('assetDigest'),
                                                   bbox=locator.get('bbox'), coordinateSystem=locator.get('coordinateSystem'))


def _check_table_cell(locator, doc):
    tables = doc.get('tables')
    if not tables:
        return ['L3_LOCATOR_KIND_UNCHECKED'], 'UNRESOLVED', None
    table = tables.get(locator.get('tableId'))
    if table is None:
        return ['L3_TABLE_MISSING'], 'INVALID', None
    row, col = locator.get('row'), locator.get('col')
    diags = []
    if type(row) is not int or type(col) is not int or not (0 <= row < table['rows'] and 0 <= col < table['cols']):
        diags.append('L3_TABLE_CELL_OUT_OF_RANGE')
    headers, notes = list(locator.get('headerRefs', ())), list(locator.get('footnoteRefs', ()))
    if any(h not in table.get('headerRefs', ()) for h in headers):
        diags.append('L3_TABLE_HEADER_REF_UNKNOWN')
    if any(n not in table.get('footnoteRefs', ()) for n in notes):
        diags.append('L3_TABLE_FOOTNOTE_REF_UNKNOWN')
    refs = dict(tableId=locator.get('tableId'), row=row, col=col, headerRefs=headers, footnoteRefs=notes)
    return diags, 'INVALID' if diags else 'VERIFIED', refs


def _check_docx_path(locator, doc):
    paths = doc.get('paths')
    if not paths:
        return ['L3_LOCATOR_KIND_UNCHECKED'], 'UNRESOLVED', None
    ok = locator.get('path') in paths
    return ([] if ok else ['L3_DOCX_PATH_MISSING']), 'VERIFIED' if ok else 'INVALID', dict(path=locator.get('path'))


def _element_checker(kind):
    def check(locator, doc):
        registry = (doc.get('elements') or {}).get(kind)
        if not registry:
            return ['L3_LOCATOR_KIND_UNCHECKED'], 'UNRESOLVED', None
        info = registry.get(locator.get('elementId'))
        if info is None:
            return ['L3_ELEMENT_MISSING'], 'INVALID', None
        diags = []
        if kind == 'CSR_FIELD' and 'bitRange' in locator:
            r, width = locator['bitRange'], info.get('width')
            if not (isinstance(r, (list, tuple)) and len(r) == 2 and all(type(v) is int for v in r)
                    and 0 <= r[0] <= r[1] and (width is None or r[1] < width)):
                diags.append('L3_BIT_RANGE_INVALID')
        if kind == 'WAVEFORM_EVENT' and 'interval' in locator:
            r = locator['interval']
            if not (isinstance(r, (list, tuple)) and len(r) == 2 and all(_num(v) for v in r) and r[0] <= r[1]):
                diags.append('L3_INTERVAL_INVALID')
        refs = {k: locator[k] for k in ('elementId', 'bitRange', 'interval') if k in locator}
        return diags, 'INVALID' if diags else 'VERIFIED', refs
    return check


REGION_KINDS = frozenset({'PDF_BBOX', 'FIGURE_REGION'})
LOCATOR_CHECKERS = {'PDF_BBOX': _check_pdf_bbox, 'FIGURE_REGION': _check_figure_region,
                    'TABLE_CELL': _check_table_cell, 'DOCX_PATH': _check_docx_path,
                    'WAVEFORM_EVENT': _element_checker('WAVEFORM_EVENT'),
                    'FSM_TRANSITION': _element_checker('FSM_TRANSITION'),
                    'CSR_FIELD': _element_checker('CSR_FIELD')}


def inspect_link(link, manifest, requirements, current_revisions=None, role_field_map=None, quote_ambiguity=None):
    """Return diagnostics and computed statuses for one link; input statuses are not trusted."""
    diags, loc, quote = [], 'PENDING', 'UNKNOWN'
    ambiguous, locator_refs, recognition = [], None, 'NOT_APPLICABLE'
    candidates_truncated = False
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
    if not isinstance(locator, dict):
        diags.append('L3_LOCATOR_MALFORMED')
        locator = {}
    if doc is None:
        diags.append('L2_REVISION_UNKNOWN')
        loc = 'UNRESOLVED' if link.get('external') else 'INVALID'
    elif not link.get('sourceDigest') or not doc.get('digest') or doc.get('digest') != link.get('sourceDigest'):
        diags.append('L2_DIGEST_MISMATCH')
        loc = 'INVALID'
    elif not link.get('sourceId') or doc.get('sourceId') != link.get('sourceId') or \
            link.get('occurrenceId') not in doc.get('occurrences', ()):
        diags.append('L1_SOURCE_OR_OCCURRENCE_MISSING')
        loc = 'INVALID'
    elif locator.get('kind') == 'TEXT_SPAN' and locator.get('textView') not in (None, 'ORIGINAL', 'OCCURRENCE'):
        diags.append('L3_TEXT_VIEW_UNKNOWN')
        loc = 'INVALID'
    elif locator.get('textView') == 'OCCURRENCE' and (not link.get('occurrenceDigest') or
            link.get('occurrenceDigest') != doc.get('occurrenceDigests', {}).get(link.get('occurrenceId'))):
        diags.append('L2_OCCURRENCE_DIGEST_MISMATCH')
        loc = 'INVALID'
    elif current_revisions and current_revisions.get(link['sourceId']) not in (None, link['documentRevisionId']):
        diags.append('L2_REVISION_SUPERSEDED')
        loc = 'STALE'
    elif locator.get('kind') not in TEXT_KINDS:
        # Kind-specific structural check; without a manifest registry for the kind nothing is guessed.
        checker = LOCATOR_CHECKERS.get(locator.get('kind'))
        quote = 'NOT_TEXT'
        if checker is None:
            diags.append('L3_LOCATOR_KIND_UNCHECKED')
            loc = 'UNRESOLVED'
        else:
            cdiags, loc, locator_refs = checker(locator, doc)
            diags.extend(cdiags)
            if loc == 'VERIFIED':
                recognition = 'UNRECOGNIZED' if locator.get('kind') in REGION_KINDS else 'NOT_APPLICABLE'
    else:
        text = (doc.get('occurrenceTexts', {}).get(link.get('occurrenceId'), '')
                if locator.get('textView') == 'OCCURRENCE' else doc.get('text', ''))
        s, e = locator.get('start'), locator.get('end')
        if (locator.get('offsetUnit') != 'UNICODE_CODE_POINT' or type(s) is not int
                or type(e) is not int or not 0 <= s < e <= len(text)):
            diags.append('L3_LOCATOR_OUT_OF_RANGE')
            loc = 'INVALID'
        elif locator.get('textView') != 'OCCURRENCE' and len(doc.get('occurrences', ())) > 1 and \
                link.get('occurrenceId') not in doc.get('occurrenceRanges', {}):
            diags.append('L3_OCCURRENCE_RANGE_UNKNOWN')
            loc = 'UNRESOLVED'
        elif locator.get('textView') != 'OCCURRENCE' and link.get('occurrenceId') in doc.get('occurrenceRanges', {}) and \
                not (doc['occurrenceRanges'][link['occurrenceId']][0] <= s < e <=
                     doc['occurrenceRanges'][link['occurrenceId']][1]):
            diags.append('L3_OCCURRENCE_RANGE_MISMATCH')
            loc = 'INVALID'
        else:
            loc = 'VERIFIED'
            supplied_quote = link.get('quote')
            if not isinstance(supplied_quote, str) or not supplied_quote.strip():
                quote = 'MISMATCH'
                diags.append('L4_QUOTE_MISSING_OR_MALFORMED')
            else:
                quote = _quote_status(text[s:e], supplied_quote)
            if quote == 'MISMATCH':
                diags.append('L4_QUOTE_MISMATCH')
                # Repetitive generated RTL can contain millions of matches.
                # Return a bounded preview and explicitly report truncation.
                ambiguous = find_occurrences(text, supplied_quote, limit=65) if isinstance(supplied_quote, str) else []
                candidates_truncated = len(ambiguous) > 64
                ambiguous = ambiguous[:64]
            elif (quote_ambiguity[link['quote']] if quote_ambiguity is not None and link.get('quote') in quote_ambiguity
                  else _has_second_occurrence(text, link.get('quote', ''))):
                diags.append('L4_QUOTE_AMBIGUOUS_OCCURRENCES')
    allowed = (role_field_map or {}).get(link.get('fieldPath'))
    if allowed is not None and role in SUPPORT_ROLES and role not in allowed:
        diags.append('L5_ROLE_FIELD_MISMATCH')
    review = link.get('reviewStatus', 'PENDING')
    if review == 'APPROVED' and not (isinstance(link.get('approvedBy'), str) and link['approvedBy'].strip()):
        review = 'STALE' if loc == 'STALE' else 'PENDING'
        diags.append('REVIEW_APPROVAL_NOT_HUMAN')
    if review == 'REJECTED' and not (isinstance(link.get('reviewedBy'), str) and link['reviewedBy'].strip()):
        review = 'PENDING'
        diags.append('REVIEW_REJECTION_NOT_HUMAN')
    invalid_evidence = (loc != 'VERIFIED' or quote not in ('EXACT', 'NORMALIZED', 'NOT_TEXT')
                        or any(d.startswith(('L1_', 'L5_')) for d in diags))
    if review == 'APPROVED' and invalid_evidence:
        review = 'STALE' if loc == 'STALE' else 'PENDING'
        diags.append('REVIEW_APPROVAL_DROPPED')
    semantic = link.get('semanticStatus', 'PENDING')
    if semantic not in ('PENDING', 'SUPPORTED', 'PARTIALLY_SUPPORTED', 'CONTRADICTED', 'UNCERTAIN'):
        diags.append('L6_SEMANTIC_STATUS_UNKNOWN')
        semantic = 'PENDING'
    return dict(linkId=link.get('linkId'), locationStatus=loc, quoteStatus=quote,
                semanticStatus=semantic, reviewStatus=review,
                diagnostics=diags, quoteCandidates=ambiguous, quoteCandidatesTruncated=candidates_truncated, locatorRefs=locator_refs,
                recognitionStatus=recognition)


def _is_valid_support(link, res):
    return (link.get('role') in SUPPORT_ROLES and res['locationStatus'] == 'VERIFIED'
            and not any(d.startswith(('L1_', 'L5_')) for d in res['diagnostics'])
            and res['quoteStatus'] in ('EXACT', 'NORMALIZED'))


def _dedupe_key(link):
    loc = _locator(link)
    location = (('TEXT_SPAN', json.dumps([loc.get('textView') or 'ORIGINAL', loc.get('offsetUnit'),
                                          loc.get('start'), loc.get('end')], sort_keys=True))
                if loc.get('kind') == 'TEXT_SPAN' else json.dumps(loc, sort_keys=True, separators=(',', ':')))
    return (link.get('requirementDraftId'), link.get('requirementRevision'), link.get('fieldPath'),
            link.get('documentRevisionId'), link.get('occurrenceId'), location, link.get('role'))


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


def review_obligations(links, results):
    """L6 semantic-review obligations; ids are derived from linkId, never chosen by AI."""
    out = []
    for l in links:
        res = results[l['linkId']]
        if not res.get('counted', True) or res['locationStatus'] != 'VERIFIED' or l.get('role') == CONTEXT:
            continue
        reasons = ['QUOTE_MATCH_IS_NOT_SEMANTIC_SUPPORT']
        if res['quoteStatus'] == 'NOT_TEXT':
            reasons.append('NON_TEXT_LOCATION_ONLY')
        if res['recognitionStatus'] == 'UNRECOGNIZED':
            reasons.append('FIGURE_SEMANTICS_UNRECOGNIZED')
        if res['quoteStatus'] in ('NORMALIZED', 'PARTIAL'):
            reasons.append('QUOTE_NOT_EXACT')
        if 'L4_QUOTE_AMBIGUOUS_OCCURRENCES' in res['diagnostics']:
            reasons.append('QUOTE_AMBIGUOUS')
        if 'L5_ROLE_FIELD_MISMATCH' in res['diagnostics']:
            reasons.append('ROLE_FIELD_MISMATCH_CANDIDATE')
        if res['semanticStatus'] in ('PARTIALLY_SUPPORTED', 'CONTRADICTED', 'UNCERTAIN'):
            reasons.append('SEMANTIC_' + res['semanticStatus'])
        if res['semanticStatus'] == 'SUPPORTED' and res['reviewStatus'] == 'APPROVED' and len(reasons) == 1:
            continue
        out.append(dict(obligationId='L6-' + l['linkId'], linkId=l['linkId'], level='L6',
                        reasons=reasons, status='PENDING'))
    return out


def _quote_indexes(links, manifest):
    """Batch exact quote ambiguity checks for large shared text views."""
    groups = defaultdict(set)
    for link in links:
        loc = _locator(link)
        q = link.get('quote')
        if loc.get('kind') == 'TEXT_SPAN' and isinstance(q, str) and len(q) >= 8:
            key = (link.get('documentRevisionId'), link.get('occurrenceId') if loc.get('textView') == 'OCCURRENCE' else None)
            groups[key].add(q)
    indexes = {}
    for (revision, occurrence), quotes in groups.items():
        doc = manifest.get('documents', {}).get(revision) or {}
        text = doc.get('occurrenceTexts', {}).get(occurrence, '') if occurrence is not None else doc.get('text', '')
        if len(quotes) < 32 or len(text) < 4096:
            continue
        buckets = defaultdict(list)
        for q in quotes:
            buckets[q[:8]].append(q)
        # Very common prefixes are cheaper to check with the native string search.
        buckets = {prefix: qs for prefix, qs in buckets.items() if len(qs) <= 64}
        counts = {q: 0 for qs in buckets.values() for q in qs}
        for i in range(len(text) - 7):
            for q in buckets.get(text[i:i + 8], ()):
                if counts[q] < 2 and text.startswith(q, i):
                    counts[q] += 1
        indexes[(revision, occurrence)] = {q: n > 1 for q, n in counts.items()}
    return indexes


def build_ledger(links, manifest, requirements, sections, current_revisions=None,
                 denominator_provisional=False, role_field_map=None):
    """Index links both ways and compute unmapped sections / under-evidenced fields."""
    links, sections = list(links), list(sections)
    ids = [l.get('linkId') for l in links]
    if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('unique link ids required')
    section_ids = [s.get('sectionId') for s in sections]
    if any(not isinstance(i, str) or not i for i in section_ids) or len(set(section_ids)) != len(section_ids):
        raise ValueError('unique section ids required')
    if any(not s.get('locator') and (type(s.get('start')) is not int or type(s.get('end')) is not int or
           not 0 <= s['start'] < s['end']) for s in sections):
        raise ValueError('invalid section range')
    results, seen, duplicates = {}, {}, []
    quote_indexes = _quote_indexes(links, manifest)
    by_field, by_section = defaultdict(list), defaultdict(list)
    for link in links:
        loc = _locator(link)
        qkey = (link.get('documentRevisionId'), link.get('occurrenceId') if loc.get('textView') == 'OCCURRENCE' else None)
        res = inspect_link(link, manifest, requirements, current_revisions, role_field_map, quote_indexes.get(qkey))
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
                   and results[l['linkId']]['counted'] and results[l['linkId']]['locationStatus'] == 'VERIFIED'
                   and results[l['linkId']]['quoteStatus'] in ('EXACT', 'NORMALIZED')
                   and not any(d.startswith(('L1_', 'L5_')) for d in results[l['linkId']]['diagnostics'])]
    for l in valid + contradicts:
        by_field[(l['requirementDraftId'], l['fieldPath'])].append(l['linkId'])

    link_by_id = {l['linkId']: l for l in links}
    non_text = defaultdict(list)
    for l in links:
        r = results[l['linkId']]
        if r['counted'] and r['quoteStatus'] == 'NOT_TEXT' and r['locationStatus'] == 'VERIFIED' \
                and l.get('role') in SUPPORT_ROLES \
                and not any(d.startswith(('L1_', 'L5_')) for d in r['diagnostics']):
            non_text[(l['requirementDraftId'], l['fieldPath'])].append(l['linkId'])
    index, non_text_index = defaultdict(list), defaultdict(list)
    for l in valid + contradicts:
        if l['locator'].get('kind') in TEXT_KINDS:
            index[(l['documentRevisionId'], l['occurrenceId'], l['locator'].get('textView') or 'ORIGINAL')].append(l)
    for l in links:
        r = results[l['linkId']]
        if (r['counted'] and r['locationStatus'] == 'VERIFIED' and r['quoteStatus'] == 'NOT_TEXT'
                and l.get('role') in SUPPORT_ROLES | {'CONTRADICTS'}
                and not any(d.startswith(('L1_', 'L5_')) for d in r['diagnostics'])):
            loc_key = json.dumps(l['locator'], sort_keys=True, separators=(',', ':'))
            non_text_index[(l['documentRevisionId'], l['occurrenceId'], loc_key)].append(l)
    starts, maxend = {}, {}
    for k, ls in index.items():
        ls.sort(key=lambda l: l['locator']['start'])
        starts[k] = [l['locator']['start'] for l in ls]
        m, run = 0, []
        for l in ls:
            m = max(m, l['locator']['end'])
            run.append(m)
        maxend[k] = run
    section_rows, coverage_spans, denominator_spans = [], defaultdict(list), defaultdict(list)
    for sec in sections:
        if sec.get('locator'):
            loc_key = json.dumps(sec['locator'], sort_keys=True, separators=(',', ':'))
            hits = non_text_index.get((sec['documentRevisionId'], sec['occurrenceId'], loc_key), [])
            status = ('CONFLICT' if any(l['role'] == 'CONTRADICTS' for l in hits) else
                      'NON_TEXT_CANDIDATE' if hits else sec.get('disposition') or 'UNMAPPED')
            section_rows.append(dict(sectionId=sec['sectionId'], status=status, linkIds=[l['linkId'] for l in hits],
                                     coveredCodePoints=0, length=0))
            by_section[sec['sectionId']] = [l['linkId'] for l in hits]
            continue
        hits, spans, conflict = [], [], False
        k = (sec['documentRevisionId'], sec['occurrenceId'], sec.get('textView') or 'ORIGINAL')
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
            status = 'PARTIALLY_LINKED' if covered < length else 'EXTRACTED'
        else:
            status = sec.get('disposition') or 'UNMAPPED'
        section_rows.append(dict(sectionId=sec['sectionId'], status=status, linkIds=hits,
                                 coveredCodePoints=covered, length=length))
        coverage_spans[k].extend(spans)
        denominator_spans[k].append((sec['start'], sec['end']))

    field_rows = []
    for rid, req in requirements.items():
        for path, spec in req.get('fields', {}).items():
            ids = by_field.get((rid, path), [])
            support = [i for i in ids if link_by_id[i]['role'] != 'CONTRADICTS']
            contra = [i for i in ids if link_by_id[i]['role'] == 'CONTRADICTS']
            origin = spec.get('origin', 'EXPLICIT')
            if origin == 'INFERRED':
                support = [i for i in support if link_by_id[i]['role'] == 'DERIVATION_PREMISE']
            if contra:
                status = 'CONTRADICTORY_EVIDENCE'
            elif origin == 'INFERRED' and support:
                status = ('INFERENCE_PREMISES_EVIDENCED' if spec.get('assumptions') else
                          'INFERENCE_ASSUMPTIONS_MISSING')
            elif origin == 'INFERRED':
                status = 'INFERENCE_PREMISE_MISSING'
            elif support:
                status = 'EVIDENCED'
            elif spec.get('absent'):
                status = 'EXPLICIT_ABSENCE_WITHOUT_EVIDENCE'
            elif spec.get('unspecified'):
                status = 'UNSPECIFIED'
            elif non_text.get((rid, path)):
                status = 'NON_TEXT_CANDIDATE_ONLY'
            else:
                status = 'NO_EVIDENCE'
            field_rows.append(dict(requirementDraftId=rid, fieldPath=path, origin=origin,
                                   status=status, supportLinkIds=support, contradictLinkIds=contra,
                                   nonTextCandidateLinkIds=non_text.get((rid, path), [])))
    needing = [f for f in field_rows if f['status'] != 'UNSPECIFIED']
    approvable = dict.fromkeys(requirements, True)
    semantic_approvable = dict.fromkeys(requirements, True)
    for f in needing:
        if (f['origin'] == 'EXPLICIT' and f['status'] != 'EVIDENCED' or
                f['origin'] == 'INFERRED' and f['status'] != 'INFERENCE_PREMISES_EVIDENCED'):
            approvable[f['requirementDraftId']] = False
        if f['origin'] in ('EXPLICIT', 'INFERRED') and not any(
                results[i]['semanticStatus'] == 'SUPPORTED' and results[i]['reviewStatus'] == 'APPROVED'
                for i in f['supportLinkIds']):
            semantic_approvable[f['requirementDraftId']] = False
    for rid in requirements:
        semantic_approvable[rid] = semantic_approvable[rid] and approvable[rid]

    def rate(n, d):
        return None if d == 0 else n / d

    all_res = [r for r in results.values() if r['counted']]
    text_res = [r for r in all_res if r['quoteStatus'] != 'NOT_TEXT']
    metrics = dict(
        sectionMappingRate=rate(sum(r['status'] == 'EXTRACTED' for r in section_rows), len(section_rows)),
        fieldEvidenceRate=rate(sum(f['status'] in ('EVIDENCED', 'INFERENCE_PREMISES_EVIDENCED') for f in needing), len(needing)),
        locationVerifiedRate=rate(sum(r['locationStatus'] == 'VERIFIED' for r in all_res), len(all_res)),
        quoteMatchRate=rate(sum(r['quoteStatus'] in ('EXACT', 'NORMALIZED') for r in text_res), len(text_res)),
        semanticReviewRate=rate(sum(r['reviewStatus'] in ('APPROVED', 'REJECTED') and
                                   r['semanticStatus'] in ('SUPPORTED', 'PARTIALLY_SUPPORTED', 'CONTRADICTED', 'UNCERTAIN')
                                   for r in all_res), len(all_res)),
        semanticCandidateRate=rate(sum(r['semanticStatus'] in ('SUPPORTED', 'PARTIALLY_SUPPORTED', 'CONTRADICTED', 'UNCERTAIN')
                                       for r in all_res), len(all_res)),
        characterCoverage=rate(sum(_union_length(v) for v in coverage_spans.values()),
                               sum(_union_length(v) for v in denominator_spans.values())),
        denominatorProvisional=denominator_provisional,
        note='Rates are separate; 100% linked does not guarantee zero extraction misses.')
    return dict(
        linkResults=results, duplicates=duplicates, fieldsBySource=dict(by_section),
        sourceToRequirements={sid: sorted({(link_by_id[i]['requirementDraftId'], link_by_id[i]['fieldPath'])
                                           for i in ids}) for sid, ids in by_section.items()},
        requirementToSources={f'{rid}{path}': ids for (rid, path), ids in by_field.items()},
        sections=section_rows, fields=field_rows, approvable=approvable, semanticallyApprovable=semantic_approvable,
        reviewObligations=review_obligations(links, results),
        l5Configured=role_field_map is not None,
        unmappedSections=[r['sectionId'] for r in section_rows if r['status'] == 'UNMAPPED'],
        partiallyLinkedSections=[r['sectionId'] for r in section_rows if r['status'] == 'PARTIALLY_LINKED'],
        metrics=metrics)


def mark_stale(links, source_id, new_revision_id):
    """Links to a superseded revision become STALE candidates; approvals are not inherited."""
    out = []
    for l in links:
        if l.get('sourceId') == source_id and l.get('documentRevisionId') != new_revision_id:
            l = dict(l, locationStatus='STALE', reviewStatus='STALE')
        out.append(l)
    return out
