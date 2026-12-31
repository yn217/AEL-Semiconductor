"""Source-side coverage ledger: expected set, processing evidence, deterministic aggregation (SEC-004, candidate contract).

The denominator is the set of source units/elements that must be given to the AI, never the AI output count.
Processing, disposition and review are independent axes. No AI call, no I/O; every figure is recomputed from the
entries so a lost cache cannot hide an unprocessed element. "Processed" is not semantic requirement recall.
"""
import hashlib
import json
from collections import Counter

PROCESSING = ('PENDING', 'QUEUED', 'RUNNING', 'PARTIAL', 'COMPLETE', 'FAILED', 'CANCELLED', 'STALE')
DISPOSITIONS = ('UNKNOWN', 'EXTRACTED', 'NO_REQUIREMENT', 'NOT_APPLICABLE', 'UNCERTAIN', 'CONFLICT')
REVIEWS = ('PENDING', 'IN_REVIEW', 'APPROVED', 'REJECTED', 'STALE')
DECOMPOSITION = ('PENDING', 'PARTIAL', 'COMPLETE', 'FAILED')
REGISTRATION = ('REGISTERED', 'MISSING', 'UNSUPPORTED', 'BLOCKED')
ROLES = ('PRIMARY', 'CONTEXT')
NEEDS_REASON = ('NO_REQUIREMENT', 'NOT_APPLICABLE')
WARNINGS = ('SEMANTIC_COVERAGE_NOT_PROVEN',)


def _digest(value):
    digest = hashlib.sha256()
    encoder = json.JSONEncoder(sort_keys=True, separators=(',', ':'))
    for chunk in encoder.iterencode(value):
        digest.update(chunk.encode())
    return digest.hexdigest()


def _str(value):
    return isinstance(value, str) and bool(value)


def ratio(numerator, denominator, state, scope_digest):
    """Zero denominator is None (no target), never 100%; a provisional ratio is flagged, never a final completion rate."""
    percent = round(100 * numerator / denominator, 2) if denominator else None
    if denominator and numerator < denominator:
        percent = min(percent, 99.99)
    return dict(numerator=numerator, denominator=denominator, state=state, scopeDigest=scope_digest,
                percent=percent,
                provisional=state != 'FIXED', complete=bool(denominator) and numerator == denominator and state == 'FIXED')


def validate_scope(scope):
    if not isinstance(scope, dict):
        raise ValueError('scope must be an object')
    for key in ('coverageScopeId', 'projectId', 'snapshotId', 'profileId', 'inventoryDigest', 'decompositionDigest', 'policyVersion'):
        if not _str(scope.get(key)):
            raise ValueError('scope needs ' + key)
    if scope.get('denominatorState', 'PROVISIONAL') not in ('PROVISIONAL', 'FIXED', 'SUPERSEDED'):
        raise ValueError('invalid denominatorState')
    documents, units, entries = scope.get('documents', []), scope.get('units', []), scope.get('entries', [])
    if not all(isinstance(x, list) for x in (documents, units, entries)):
        raise ValueError('documents, units and entries must be lists')
    seen = set()
    for doc in documents:
        if not isinstance(doc, dict) or not _str(doc.get('sourceId')) or doc['sourceId'] in seen \
                or doc.get('registration') not in REGISTRATION:
            raise ValueError('invalid document')
        seen.add(doc['sourceId'])
    unit_ids = set()
    for unit in units:
        if not isinstance(unit, dict) or not _str(unit.get('unitRef')) or unit['unitRef'] in unit_ids \
                or not _str(unit.get('kind')) or unit.get('decomposition') not in DECOMPOSITION \
                or not _str(unit.get('sourceId')):
            raise ValueError('invalid unit')
        count = unit.get('elementCount')
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError('invalid elementCount: ' + unit['unitRef'])
        if unit['sourceId'] not in seen:
            raise ValueError('unit references unknown source: ' + unit['unitRef'])
        unit_ids.add(unit['unitRef'])
    unit_sources = {unit['unitRef']: unit['sourceId'] for unit in units}
    ids = set()
    for entry in entries:
        if not isinstance(entry, dict) or not _str(entry.get('entryId')) or entry['entryId'] in ids:
            raise ValueError('each entry needs a unique entryId')
        ids.add(entry['entryId'])
        if entry.get('processingRole') not in ROLES or entry.get('processingState') not in PROCESSING \
                or entry.get('disposition', 'UNKNOWN') not in DISPOSITIONS \
                or entry.get('reviewState', 'PENDING') not in REVIEWS or entry.get('unitRef') not in unit_ids \
                or not _str(entry.get('sourceId')):
            raise ValueError('invalid entry: ' + entry['entryId'])
        for key in ('attemptRefs', 'requirementRefs', 'unprocessedRanges'):
            if not isinstance(entry.get(key, []), list):
                raise ValueError(key + ' must be a list: ' + entry['entryId'])
        if entry['processingRole'] == 'PRIMARY' and entry['sourceId'] != unit_sources[entry['unitRef']]:
            raise ValueError('primary entry references a different source: ' + entry['entryId'])
        for key in ('attemptRefs', 'requirementRefs'):
            if not all(_str(ref) for ref in entry.get(key, [])):
                raise ValueError('invalid ' + key + ': ' + entry['entryId'])
    by_id = {entry['entryId']: entry for entry in entries}
    for entry in entries:
        parent = entry.get('parentId')
        if parent is not None and parent not in ids:
            raise ValueError('unknown parentId: ' + entry['entryId'])
        if parent is not None and (by_id[parent]['unitRef'] != entry['unitRef']
                                   or by_id[parent]['sourceId'] != entry['sourceId']):
            raise ValueError('parent belongs to a different source unit: ' + entry['entryId'])
    # Walk each chain once. Cycles otherwise remove every member as a container.
    checked = set()
    for entry_id in by_id:
        chain = set()
        current = entry_id
        while current is not None and current not in checked:
            if current in chain:
                raise ValueError('cyclic entry containment: ' + current)
            chain.add(current)
            current = by_id[current].get('parentId')
        checked.update(chain)
    return scope


def _effective(entry):
    """Current state of one entry after the deterministic checks; never trusts the declared disposition blindly."""
    state, disposition = entry['processingState'], entry.get('disposition', 'UNKNOWN')
    reasons = []
    if entry.get('resultInputDigest') is not None and entry.get('inputDigest') != entry['resultInputDigest'] \
            or entry.get('revisionId') != entry.get('currentRevisionId', entry.get('revisionId')) \
            or entry.get('resultContextDigest') is not None and entry.get('contextDigest') != entry['resultContextDigest']:
        state, reasons = 'STALE', ['INPUT_CHANGED']
    if state == 'COMPLETE':
        if not entry.get('attemptRefs'):
            state, disposition, reasons = 'PARTIAL', 'UNKNOWN', ['PROCESSING_EVIDENCE_MISSING']
        if disposition in NEEDS_REASON and not (_str(entry.get('reason')) and _str(entry.get('sourcePosition'))):
            disposition, reasons = 'UNKNOWN', ['REASON_OR_POSITION_MISSING']
        elif disposition == 'EXTRACTED' and not entry.get('requirementRefs'):
            disposition, reasons = 'UNKNOWN', ['EMPTY_EXTRACTION']
        if entry.get('unprocessedRanges'):
            state, reasons = 'PARTIAL', reasons + ['UNPROCESSED_RANGE']
    else:
        disposition = 'UNKNOWN'
    review = entry.get('reviewState', 'PENDING')
    if state == 'STALE':
        review = 'STALE'
    return state, disposition, review, reasons


def current_view(scope):
    """One effective row per PRIMARY leaf element. Attempts and CONTEXT rows never add to the processed count."""
    validate_scope(scope)
    entries = scope.get('entries', [])
    # A context-only reference does not replace its parent's processing
    # obligation. Only primary children make a primary parent a container.
    parents = {e['parentId'] for e in entries if e['processingRole'] == 'PRIMARY' and e.get('parentId')}
    rows, context, containers = {}, [], []
    completed_signatures, conflicts = {}, set()
    for entry in entries:
        if entry['processingRole'] == 'CONTEXT':
            context.append(entry['entryId'])
            continue
        if entry['entryId'] in parents:
            containers.append(entry['entryId'])
            continue
        key = (entry['sourceId'], entry['unitRef'], entry.get('elementId', entry['entryId']))
        state, disposition, review, reasons = _effective(entry)
        row = dict(entryId=entry['entryId'], sourceId=entry['sourceId'], unitRef=entry['unitRef'], state=state,
                   disposition=disposition, review=review, reasons=reasons,
                   attempts=len(set(entry.get('attemptRefs', []))), requirementRefs=sorted(set(entry.get('requirementRefs', []))),
                   unprocessedRanges=list(entry.get('unprocessedRanges', [])))
        if state == 'COMPLETE':
            signature = (disposition, review, tuple(row['requirementRefs']), entry.get('reason'),
                         entry.get('sourcePosition'), entry.get('revisionId'), entry.get('inputDigest'),
                         entry.get('contextDigest'))
            if key in completed_signatures and completed_signatures[key] != signature:
                conflicts.add(key)
            completed_signatures[key] = signature
        rank = PROCESSING.index(state) if state != 'COMPLETE' else -1
        if key not in rows or (rank, row['entryId']) < (rows[key][0], rows[key][1]['entryId']):
            rows[key] = (rank, row)
    for key in conflicts:
        # Conflicting completed results require review. Choosing whichever
        # appeared first would silently inflate the approved denominator.
        row = rows[key][1]
        row.update(state='PARTIAL', disposition='UNKNOWN', review='PENDING',
                   reasons=['CONFLICTING_COMPLETED_RESULTS'], requirementRefs=[])
    return dict(rows=[v[1] for k, v in sorted(rows.items())], contextOnly=sorted(context), containers=sorted(containers))


def denominator_summary(scope, view):
    """Compute the denominator without materializing per-state coverage lists."""
    rows, units, documents = view['rows'], scope.get('units', []), scope.get('documents', [])
    unresolved = sorted(d['sourceId'] for d in documents if d.get('unresolvedReferences'))
    observed = Counter(r['unitRef'] for r in rows)
    unit_counts = Counter(u['sourceId'] for u in units)
    document_mismatches = sorted(d['sourceId'] for d in documents
                                 if d.get('expectedUnitCount') is not None
                                 and (type(d['expectedUnitCount']) is not int
                                      or d['expectedUnitCount'] != unit_counts[d['sourceId']]))
    decomposed_all = bool(documents) and not scope.get('denominatorIssues') and all(
        u['decomposition'] == 'COMPLETE' and type(u.get('elementCount')) is int
        and u['elementCount'] == observed[u['unitRef']] for u in units
    ) and not document_mismatches and all(unit_counts[d['sourceId']] or d.get('expectedUnitCount') == 0
                                         for d in documents)
    state = 'FIXED' if scope.get('denominatorState') == 'FIXED' and decomposed_all and not unresolved \
        and all(d['registration'] == 'REGISTERED' for d in documents) else 'PROVISIONAL'
    if scope.get('denominatorState') == 'SUPERSEDED':
        state = 'SUPERSEDED'
    return state, unresolved, document_mismatches, observed


def scope_digest(scope, rows):
    """Hash the canonical JSON without allocating a second list of all IDs."""
    fields = dict(id=scope['coverageScopeId'], project=scope['projectId'], snapshot=scope['snapshotId'],
                  profile=scope['profileId'], inventory=scope['inventoryDigest'],
                  decomposition=scope['decompositionDigest'], policy=scope['policyVersion'])
    digest = hashlib.sha256(b'{')
    for index, key in enumerate(sorted((*fields, 'entries'))):
        if index:
            digest.update(b',')
        digest.update(json.dumps(key).encode() + b':')
        if key != 'entries':
            digest.update(json.dumps(fields[key], sort_keys=True, separators=(',', ':')).encode())
            continue
        digest.update(b'[')
        for i, row in enumerate(rows):
            if i:
                digest.update(b',')
            digest.update(json.dumps(row['entryId'], separators=(',', ':')).encode())
        digest.update(b']')
    digest.update(b'}')
    return digest.hexdigest()


def aggregate(scope, *, view=None, compact=False, region_limit=100):
    view = current_view(scope) if view is None else view
    rows, units, documents = view['rows'], scope.get('units', []), scope.get('documents', [])
    digest = scope_digest(scope, rows)
    state, unresolved, document_mismatches, observed = denominator_summary(scope, view)
    registered = sorted(d['sourceId'] for d in documents if d['registration'] == 'REGISTERED')
    by_kind = {}
    for u in units:
        by_kind.setdefault(u['kind'], []).append(u)
    unit_ratios = {k: ratio(sum(u['decomposition'] == 'COMPLETE' for u in v), len(v), state, digest)
                   for k, v in sorted(by_kind.items())}
    states, dispositions_count = Counter(), Counter()
    detail = {s: [] for s in PROCESSING} if not compact else None
    dispositions = {d: [] for d in DISPOSITIONS} if not compact else None
    approved, approved_count, resolved_count, regions, region_count, region_pages = [], 0, 0, [], 0, set()
    for r in rows:
        state_name = r['state']
        states[state_name] += 1
        if not compact:
            detail[state_name].append(r['entryId'])
        if state_name == 'COMPLETE':
            disp = r['disposition']
            dispositions_count[disp] += 1
            if not compact:
                dispositions[disp].append(r['entryId'])
            if r['review'] == 'APPROVED':
                approved_count += 1
                if disp in ('EXTRACTED', 'NO_REQUIREMENT', 'NOT_APPLICABLE'):
                    resolved_count += 1
                if not compact:
                    approved.append(r['entryId'])
        for g in r['unprocessedRanges']:
            region_count += 1
            region_pages.add(r['unitRef'])
            if not compact or len(regions) < region_limit:
                regions.append(dict(entryId=r['entryId'], unitRef=r['unitRef'], range=g))
    if not compact:
        for values in (*detail.values(), *dispositions.values(), approved):
            values.sort()
    complete_count = states['COMPLETE']
    unknown_count_units = sorted(u['unitRef'] for u in units if u.get('elementCount') is None)
    out = dict(
        scope=dict(coverageScopeId=scope['coverageScopeId'], projectId=scope['projectId'], snapshotId=scope['snapshotId'], profileId=scope['profileId'],
                   policyVersion=scope['policyVersion'], denominatorState=state, scopeDigest=digest),
        documentInventory=dict(ratio(len(registered), len(documents), state, digest), unresolvedReferences=unresolved,
                               ids=registered),
        unitProcessing=unit_ratios,
        sourceProcessing=dict(ratio(complete_count, len(rows), state, digest), byState={s: states[s] for s in PROCESSING}),
        sourceDisposition={d: dispositions_count[d] for d in DISPOSITIONS},
        sourceReview=dict(ratio(approved_count, complete_count, state, digest),
                          note='review targets are all current COMPLETE elements, including NO_REQUIREMENT and NOT_APPLICABLE'),
        approvalAgainstExpected=ratio(resolved_count, len(rows), state, digest),
        completionRemaining=len(rows)-resolved_count,
        unresolvedRegions=dict(count=region_count, pages=len(region_pages), regions=regions),
        unitsWithUnknownElementCount=unknown_count_units,
        documentsWithUnitCountMismatch=document_mismatches,
        unitsWithElementCountMismatch=sorted(u['unitRef'] for u in units
                                             if u.get('elementCount') is not None
                                             and u['elementCount'] != observed[u['unitRef']]),
        contextOnly=len(view['contextOnly']),
        warnings=list(WARNINGS) + (['DENOMINATOR_PROVISIONAL'] if state != 'FIXED' else [])
        + (['UNRESOLVED_REFERENCES'] if unresolved else []),
        semanticCoverageProven=False)
    if not compact:
        out['details'] = dict(byState=detail, byDisposition=dispositions, approved=approved)
    if sum(out['sourceProcessing']['byState'].values()) != len(rows) \
            or sum(out['sourceDisposition'].values()) != complete_count:
        raise ValueError('aggregate and detail counts disagree')
    return out


def iter_unprocessed(scope, view, *, include_review=False):
    """Yield unresolved items without allocating or sorting the full result."""
    unit_counts = Counter(u['sourceId'] for u in scope.get('units', []))
    for d in scope.get('documents', []):
        if d['registration'] != 'REGISTERED':
            yield dict(ref=d['sourceId'], category=d['registration'])
        if d.get('unresolvedReferences'):
            yield dict(ref=d['sourceId'], category='UNRESOLVED_REFERENCE')
        if d.get('expectedUnitCount') is not None and d['expectedUnitCount'] != unit_counts[d['sourceId']]:
            yield dict(ref=d['sourceId'], category='DOCUMENT_UNIT_COUNT_MISMATCH',
                       expected=d['expectedUnitCount'], observed=unit_counts[d['sourceId']])
    observed = Counter(r['unitRef'] for r in view['rows'])
    for u in scope.get('units', []):
        if u['decomposition'] != 'COMPLETE':
            yield dict(ref=u['unitRef'], category='DECOMPOSITION_' + u['decomposition'])
        elif u.get('elementCount') is not None and observed[u['unitRef']] != u['elementCount']:
            yield dict(ref=u['unitRef'], category='ELEMENT_COUNT_MISMATCH',
                       expected=u['elementCount'], observed=observed[u['unitRef']])
            if not observed[u['unitRef']]:
                # A known nonzero inventory with no rows also needs a
                # requeueable work item, while retaining the mismatch.
                yield dict(ref=u['unitRef'], category='NO_ENTRIES')
        elif u.get('elementCount') is not None:
            pass
        else:
            yield dict(ref=u['unitRef'], category='NO_ENTRIES' if not observed[u['unitRef']] else 'UNKNOWN_ELEMENT_COUNT')
    for r in view['rows']:
        if r['state'] != 'COMPLETE':
            yield dict(ref=r['entryId'], category=r['state'], reasons=r['reasons'])
        elif r['disposition'] == 'UNKNOWN':
            yield dict(ref=r['entryId'], category='UNKNOWN_DISPOSITION', reasons=r['reasons'])
        elif r['disposition'] in ('UNCERTAIN', 'CONFLICT'):
            yield dict(ref=r['entryId'], category=r['disposition'])
        elif r['disposition'] in NEEDS_REASON and r['review'] != 'APPROVED':
            yield dict(ref=r['entryId'], category=r['disposition'] + '_UNAPPROVED')
        elif include_review and r['review'] != 'APPROVED':
            yield dict(ref=r['entryId'], category='REVIEW_' + r['review'])


def find_unprocessed(scope, *, view=None):
    """Differences between expected and validly processed elements, including requeue candidates."""
    view = current_view(scope) if view is None else view
    items = sorted(iter_unprocessed(scope, view), key=lambda i: (i['category'], i['ref']))
    return dict(items=items, requeue=sorted({i['ref'] for i in items if i['category'] in
                                             ('PENDING', 'QUEUED', 'PARTIAL', 'FAILED', 'CANCELLED', 'STALE', 'NO_ENTRIES')}))


def axis_counts(scope):
    """Each axis is counted from its own field only, so a change on one axis never moves another."""
    view = current_view(scope)
    count = lambda values, names: {n: sum(v == n for v in values) for n in names}
    rows = view['rows']
    return dict(
        registration=count([d['registration'] for d in scope.get('documents', [])], REGISTRATION),
        decomposition=count([u['decomposition'] for u in scope.get('units', [])], DECOMPOSITION),
        processing=count([r['state'] for r in rows], PROCESSING),
        disposition=count([r['disposition'] for r in rows], DISPOSITIONS),
        review=count([r['review'] for r in rows], REVIEWS),
        denominator=scope.get('denominatorState', 'PROVISIONAL'))


class DocumentPageIndex:
    """Compute document-local denominators once per immutable scope view."""

    def __init__(self, scope, view):
        units = {}
        for u in scope.get('units', []):
            units.setdefault(u['sourceId'], []).append(u)
        rows = {}
        observed = Counter()
        for r in view['rows']:
            counts = rows.setdefault(r['sourceId'], Counter())
            counts['total'] += 1
            counts['complete'] += r['state'] == 'COMPLETE'
            counts['approved'] += r['state'] == 'COMPLETE' and r['review'] == 'APPROVED'
            observed[r['unitRef']] += 1
        self.items = []
        self.by_id = {}
        for d in sorted(scope.get('documents', []), key=lambda d: d['sourceId']):
            us, counts = units.get(d['sourceId'], []), rows.get(d['sourceId'], Counter())
            local_fixed = (scope.get('denominatorState') == 'FIXED' and not scope.get('denominatorIssues')
                           and d['registration'] == 'REGISTERED' and not d.get('unresolvedReferences')
                           and (bool(us) or d.get('expectedUnitCount') == 0)
                           and (d.get('expectedUnitCount') is None or d['expectedUnitCount'] == len(us))
                           and all(u['decomposition'] == 'COMPLETE' and type(u.get('elementCount')) is int
                                   and u['elementCount'] == observed[u['unitRef']] for u in us))
            total, complete, approved = (counts[k] for k in ('total', 'complete', 'approved'))
            item = dict(sourceId=d['sourceId'], registration=d['registration'],
                        denominatorState='FIXED' if local_fixed else 'PROVISIONAL',
                        observed=total, denominator=total if local_fixed else None,
                        processed=complete, approved=approved, unprocessed=total-complete,
                        unresolvedReferences=bool(d.get('unresolvedReferences')),
                        incompleteUnits=sum(u['decomposition'] != 'COMPLETE' or type(u.get('elementCount')) is not int
                                            or u['elementCount'] != observed[u['unitRef']] for u in us))
            self.items.append(item)
            self.by_id[d['sourceId']] = item

    def page(self, *, offset=0, limit=100, source_id=None):
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError('invalid document page')
        items = self.items if source_id is None else ([self.by_id[source_id]] if source_id in self.by_id else [])
        return dict(items=[dict(item) for item in items[offset:offset + limit]], total=len(items),
                    nextOffset=offset+limit if offset+limit < len(items) else None)


def document_summaries(scope, *, view=None, offset=0, limit=100, source_id=None):
    view = current_view(scope) if view is None else view
    return DocumentPageIndex(scope, view).page(offset=offset, limit=limit, source_id=source_id)


def reference_sources(scope, wanted=None):
    refs = {}
    def add(ref, source):
        if wanted is None or ref in wanted:
            refs.setdefault(ref, set()).add(source)
    for d in scope.get('documents', []):
        add(d['sourceId'], d['sourceId'])
    for u in scope.get('units', []):
        add(u['unitRef'], u['sourceId'])
    for e in scope.get('entries', []):
        add(e['entryId'], e['sourceId'])
    return {ref: next(iter(ids)) if len(ids) == 1 else None for ref, ids in refs.items()}


def filter_items(scope, categories, offset=0, limit=100, *, view=None, source_id=None, include_review=False):
    """Filtered detail page; the overall denominator is returned unchanged next to the in-filter count."""
    view = current_view(scope) if view is None else view
    if type(offset) is not int or offset < 0 or type(limit) is not int or limit < 1:
        raise ValueError('invalid coverage page')
    category_set = None if categories is None else set(categories)
    sources = None
    if source_id is not None:
        wanted = {source_id}
        wanted.update(u['unitRef'] for u in scope.get('units', []) if u['sourceId'] == source_id)
        wanted.update(e['entryId'] for e in scope.get('entries', []) if e['sourceId'] == source_id)
        sources = reference_sources(scope, wanted)
    # Keep only the requested sorted prefix. Do not build aggregate detail lists
    # or materialize unrelated unresolved items for a small first page.
    import heapq
    matched = 0
    def matching():
        nonlocal matched
        for item in iter_unprocessed(scope, view, include_review=include_review):
            if (category_set is None or item['category'] in category_set) and (source_id is None or sources.get(item['ref']) == source_id):
                matched += 1
                yield item
    prefix = heapq.nsmallest(offset + limit, matching(), key=lambda i: (i['category'], i['ref']))
    return dict(matched=matched, page=prefix[offset:], offset=offset, limit=limit,
                overall=dict(denominator=len(view['rows']), scopeDigest=scope_digest(scope, view['rows'])))


class ReviewPageIndex:
    """Snapshot-local ordered review items for repeated Workbench page reads."""

    def __init__(self, scope, view):
        self.documents = DocumentPageIndex(scope, view)
        self.items = sorted(iter_unprocessed(scope, view, include_review=True),
                            key=lambda item: (item['category'], item['ref']))
        self.sources = reference_sources(scope, {item['ref'] for item in self.items})
        self.by_source = {}
        for item in self.items:
            source = self.sources.get(item['ref'])
            if source is not None:
                self.by_source.setdefault(source, []).append(item)

    def page(self, offset, limit, source_id=None):
        items = self.items if source_id is None else self.by_source.get(source_id, ())
        return dict(matched=len(items), page=[dict(item, sourceId=self.sources.get(item['ref']))
                                             for item in items[offset:offset + limit]])


def validate_result(manifest, result):
    """Compare returned ids with the manifest; the AI completion flag alone is never accepted."""
    if not isinstance(manifest, dict) or not isinstance(manifest.get('primaryIds'), list) \
            or not _str(manifest.get('revisionId')) or not isinstance(manifest.get('inputDigests'), dict):
        raise ValueError('invalid manifest')
    problems, accepted = [], []
    if not isinstance(result, dict) or not isinstance(result.get('items'), list):
        return dict(accepted=[], problems=[dict(kind='INVALID_JSON')], missing=sorted(manifest['primaryIds']), hold=True)
    if not all(_str(rid) for rid in manifest['primaryIds']):
        raise ValueError('manifest IDs must be nonempty strings')
    expected, seen = set(manifest['primaryIds']), set()
    if len(expected) != len(manifest['primaryIds']) or not all(
            _str(rid) and _str(manifest['inputDigests'].get(rid)) for rid in expected):
        raise ValueError('manifest requires unique IDs and input digests')
    duplicate_ids = set()
    if result.get('truncated') is True:
        problems.append(dict(kind='TRUNCATED'))
    for item in result['items']:
        rid = item.get('id') if isinstance(item, dict) else None
        if not _str(rid):
            problems.append(dict(kind='INVALID_ITEM'))
            continue
        bad = None
        if rid in seen:
            bad = 'DUPLICATE_ID'
            duplicate_ids.add(rid)
        elif rid not in expected:
            bad = 'RANGE_OR_UNKNOWN_ID' if rid in manifest.get('knownIds', ()) else 'UNKNOWN_ID'
        elif item.get('revisionId') != manifest['revisionId']:
            bad = 'REVISION_MISMATCH'
        elif item.get('inputDigest') != manifest['inputDigests'].get(rid):
            bad = 'DIGEST_MISMATCH'
        elif item.get('disposition') in NEEDS_REASON and not (_str(item.get('reason')) and _str(item.get('sourcePosition'))):
            bad = 'REASON_OR_POSITION_MISSING'
        seen.add(rid)
        if bad:
            problems.append(dict(kind=bad, id=rid))
        else:
            accepted.append(rid)
    missing = sorted(expected - seen)
    if missing:
        problems.append(dict(kind='MISSING_IDS', ids=missing))
    unsafe = any(p['kind'] in ('INVALID_ITEM', 'TRUNCATED') for p in problems)
    accepted = sorted(set(accepted) - duplicate_ids) if not unsafe else []
    return dict(accepted=accepted, problems=problems, missing=missing,
                hold=unsafe, partial=bool(accepted) and bool(problems) and not unsafe)
