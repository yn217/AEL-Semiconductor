"""Read-only project-local candidate previews, outside the canonical sidecar."""
from functools import lru_cache
from collections import OrderedDict
from threading import Lock
import json
from model_loader import safe_path
from model_loader import profiles
from decision_table import DecisionTablePreview
from preview_file import read_preview

_FORMAL_CACHE_INIT = Lock()


def _registered_table(model, table_id):
    """Reuse compiled, read-only tables within one immutable model snapshot."""
    from sael.combination import canonical_combination_read as canonical
    with _FORMAL_CACHE_INIT:
        cache = getattr(model, "_decision_preview_tables", None)
        if cache is None:
            cache = model._decision_preview_tables = (
                canonical.records(model, "DecisionTable"), OrderedDict(), Lock())
    records, compiled, lock = cache
    if not records:
        if table_id is not None:
            raise ValueError("Registered decision table unavailable")
        return None
    key = table_id or min(records)
    if key not in records:
        raise ValueError("Registered decision table unavailable")
    with lock:
        if key not in compiled:
            compiled[key] = canonical.table(model, key)
            if len(compiled) > 16:
                compiled.popitem(last=False)
        compiled.move_to_end(key)
        return compiled[key]


@lru_cache(maxsize=4)
def _compile_preview(raw, reviewed=()):
    # Content-keyed, bounded cache. Evaluation never mutates the compiled table.
    table = json.loads(raw)
    preview = DecisionTablePreview(table, verified_rule_ids=reviewed)
    anchors = frozenset(a for rule in table["rules"] for value in rule["expectations"].values()
                        for a in value["sourceAnchorRefs"])
    return table, preview, anchors


def _trace_state(model, trace, reviewed):
    review = model.reviews.get(trace['id'])
    state = review['decision'] if review else 'stale' if trace['id'] in reviewed else 'proposed'
    return None if state in ('rejected', 'stale') else state


def _anchor_items(model, trace, state):
    items = []
    for ref in trace['anchors']:
        key = ref['anchorId']
        anchor = model.records.get(key)
        if not anchor or anchor['kind'] != 'Anchor' or key not in model.resolved or key not in model.anchor_spans:
            continue
        artifact = model.records.get(anchor['artifact'], {})
        if artifact.get('artifactKind') not in ('rtl', 'sva', 'test', 'uvm', 'checker', 'coverage'):
            continue
        items.append(dict(traceId=trace['id'], anchorId=key, artifact=anchor['artifact'],
                          hash=getattr(model.sources.get(anchor['artifact']), 'hash', None),
                          span=model.anchor_spans[key], reviewState=state, relation=trace['relation'],
                          artifactKind=artifact['artifactKind']))
    return items


def build_link_index(model):
    """Index only explicit shared source anchors and direct trace records.

    Shared source anchors suggest a relationship to the requirement. They do
    not establish that a particular decision cell is implemented by a trace.
    A requirement reaches pattern artifacts only through its verified_by pattern
    trace followed by the pattern's realized_by / observed_by traces.
    """
    owners, traces, pattern_links, pattern_hops = {}, {}, {}, {}
    for requirement in model.by_kind.get('Requirement', ()):
        if model.profile not in profiles(requirement) or requirement['lifecycle'] == 'deprecated':
            continue
        for anchor in requirement.get('sourceAnchors', ()):
            owners.setdefault(anchor, []).append(requirement['id'])
    reviewed = {r['targetId'] for r in model.by_kind.get('Review', ())}
    for trace in model.by_kind.get('Trace', ()):
        if (trace['id'] not in model.valid_traces or model.profile not in trace['scope']
                or trace['lifecycle'] == 'deprecated'):
            continue
        relation, source = trace['relation'], trace['from']['id']
        if relation in ('realized_by', 'observed_by'):
            state = _trace_state(model, trace, reviewed)
            if state:
                pattern_hops.setdefault(source, []).extend(_anchor_items(model, trace, state))
        elif relation in ('implemented_by', 'verified_by'):
            state = _trace_state(model, trace, reviewed)
            if not state:
                continue
            traces.setdefault(source, []).extend(_anchor_items(model, trace, state))
            pattern = trace['to']['id'] if relation == 'verified_by' else None
            if pattern and model.records.get(pattern, {}).get('kind') == 'VerificationPattern':
                pattern_links.setdefault(source, []).append((pattern, trace['id'], state))
    for requirement, links in pattern_links.items():
        for pattern, trace_id, pattern_state in links:
            for item in pattern_hops.get(pattern, ()):
                traces.setdefault(requirement, []).append(
                    dict(item, patternId=pattern, patternTraceId=trace_id, patternReviewState=pattern_state))
    for values in owners.values():
        values.sort()
    for values in traces.values():
        values.sort(key=lambda item: (item['traceId'], item['anchorId']))
    return owners, traces, OrderedDict()


def related_links(model, anchor_ids):
    if not anchor_ids:
        return {}
    with model.preview_link_lock:
        if model.preview_link_index is None:
            model.preview_link_index = build_link_index(model)
        owners, traces, summaries = model.preview_link_index
    result = {}
    for anchor in sorted(anchor_ids):
        with model.preview_link_lock:
            cached = summaries.get(anchor)
            if cached is not None:
                summaries.move_to_end(anchor)
        if cached is not None:
            result[anchor] = cached
            continue
        items = [dict(item, requirementId=owner) for owner in owners.get(anchor, ())
                 for item in traces.get(owner, ())]
        summary = dict(items=items, total=len(items))
        with model.preview_link_lock:
            summaries[anchor] = summary
            summaries.move_to_end(anchor)
            while len(summaries) > 2048:
                summaries.popitem(last=False)
        result[anchor] = summary
    return result


def related_patterns(model, anchor_ids):
    """Return explicit requirement-to-pattern links even without code traces."""
    anchor_ids = set(anchor_ids)
    if not anchor_ids or not getattr(model, 'by_kind', None):
        return {}
    with model.preview_link_lock:
        index = getattr(model, 'preview_pattern_index', None)
        if index is None:
            index = model.preview_pattern_index = _pattern_index(model)
    owners, patterns = index
    return {anchor: sorted((item for owner in owners.get(anchor, ()) for item in patterns.get(owner, ())),
                           key=lambda item: (item['patternId'], item['traceId']))
            for anchor in anchor_ids if any(owner in patterns for owner in owners.get(anchor, ()))}


def _pattern_index(model):
    """Build once per immutable model snapshot, including links without RTL."""
    owners = {}
    for req in getattr(model, 'by_kind', {}).get('Requirement', ()):
        if model.profile not in profiles(req) or req.get('lifecycle') == 'deprecated':
            continue
        for anchor in set(req.get('sourceAnchors', ())):
            owners.setdefault(anchor, []).append(req['id'])
    requirement_ids = {owner for values in owners.values() for owner in values}
    patterns = {}
    reviewed = {r['targetId'] for r in getattr(model, 'by_kind', {}).get('Review', ())}
    for trace in getattr(model, 'by_kind', {}).get('Trace', ()):
        if (trace['relation'] != 'verified_by' or trace.get('lifecycle') == 'deprecated'
                or trace['id'] not in model.valid_traces or model.profile not in trace['scope']):
            continue
        req, target = trace['from']['id'], trace['to']
        pattern = model.records.get(target['id'], {})
        if (req not in requirement_ids or pattern.get('kind') != 'VerificationPattern'
                or pattern.get('lifecycle') == 'deprecated' or model.profile not in profiles(pattern)):
            continue
        state = _trace_state(model, trace, reviewed)
        if not state:
            continue
        item = dict(requirementId=req, patternId=target['id'], traceId=trace['id'], reviewState=state,
                    checkpointId=target.get('fieldId'))
        patterns.setdefault(req, []).append(item)
    return owners, patterns


def related_execution_evidence(model, anchor_ids):
    """Project run results through approved requirement-to-pattern links."""
    anchor_ids = set(anchor_ids)
    if not anchor_ids:
        return {}
    with model.preview_link_lock:
        index = getattr(model, 'preview_execution_index', None)
        if index is None:
            index = model.preview_execution_index = _execution_evidence_index(model)
    return {anchor: index[anchor] for anchor in anchor_ids if anchor in index}


def _execution_evidence_index(model):
    """Build the bounded per-anchor projection once for an immutable snapshot."""
    owners = {}
    for req in model.by_kind.get('Requirement', ()):
        if model.profile not in profiles(req) or req['lifecycle'] == 'deprecated':
            continue
        for anchor in set(req.get('sourceAnchors', ())):
            owners.setdefault(req['id'], []).append(anchor)
    patterns = {}
    for trace in model.by_kind.get('Trace', ()):
        if (trace['relation'] != 'verified_by' or trace['lifecycle'] == 'deprecated' or trace['id'] not in model.valid_traces
                or model.profile not in trace['scope']
                or model.reviews.get(trace['id'], {}).get('decision') != 'approved'):
            continue
        req, pattern = trace['from']['id'], trace['to']
        if req in owners and model.records.get(pattern['id'], {}).get('kind') == 'VerificationPattern':
            patterns.setdefault(pattern['id'], []).append((req, pattern.get('fieldId')))
    results = {}
    for run in sorted(model.by_kind.get('EvidenceRun', ()), key=lambda r: (r['runId'], r['id'])):
        if run['profileId'] != model.profile or run['lifecycle'] == 'deprecated':
            continue
        freshness = model.runs.get(run['id'], 'unknown')
        for result in run['results']:
            for req, checkpoint in patterns.get(result['patternId'], ()):
                if checkpoint and checkpoint != result['checkpointId']:
                    continue
                artifact, span = result.get('artifactId'), result.get('span')
                jump = (dict(artifact=artifact, span=span, hash=getattr(model.sources.get(artifact), 'hash', None))
                        if freshness in ('current', 'demo') and span
                        and artifact in run['artifacts'] and artifact in model.sources else None)
                item = dict(runId=run['runId'], patternId=result['patternId'], checkpointId=result['checkpointId'],
                            requirementId=req, status=result['status'], freshness=freshness, jump=jump)
                for anchor in owners[req]:
                    entries = results.setdefault(anchor, [])
                    if len(entries) < 20:
                        entries.append(item)
    return results


def decision_review_context(model, table_id, digest):
    import decision_rule_review
    import decision_case_review
    from hashlib import sha256
    reviews = decision_rule_review.current(model, (model.profile, model.snapshot_id, table_id, digest))
    case_generation = decision_case_review.generation(model)
    review_digest = sha256(json.dumps([reviews, case_generation], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return reviews, review_digest


def decision_page(model, start=0, size=50, filters=None, gaps_only=False, draft=False, search="", *,
                  include_evidence=True, table_id=None):
    from hashlib import sha256
    registered = _registered_table(model, table_id) if not draft else None
    formal = registered is not None
    if table_id is not None and draft:
        raise ValueError("Registered decision table unavailable")
    if draft:
        import decision_drafts
        from hashlib import sha256
        candidate = decision_drafts.load(model)
        if candidate["revision"] != draft or candidate.get("stale"):
            raise decision_drafts.DecisionDraftConflict("Current draft unavailable")
        raw = json.dumps(candidate["table"], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        digest = sha256(raw).hexdigest()
    elif formal:
        table, preview, digest = registered
        ids = {a for rule in table["rules"] for value in rule["expectations"].values()
               for a in value["sourceAnchorRefs"]}
    else:
        path = safe_path(model.root, "analysis/decision-table-preview.json")
        raw, digest = read_preview(path)
    if not formal:
        table, preview, ids = _compile_preview(raw)
    if table["profileId"] != model.profile:
        raise ValueError("Decision preview profile differs")
    if formal:
        review_digest = sha256(json.dumps([model.snapshot_id, model.profile, digest],
                                         separators=(',', ':')).encode()).hexdigest()
    else:
        reviews, review_digest = decision_review_context(model, table["id"], digest)
        approved = tuple(sorted(key for key, review in reviews.items() if review["decision"] == "approved"))
        if approved:
            _, preview, _ = _compile_preview(raw, approved)
    page = preview.page(start, size, filters, gaps_only, search)
    import decision_case_review
    classifications = {} if formal else decision_case_review.read(model, digest, table['id'], [row['id'] for row in page['rows']])
    for row in page['rows']:
        review = classifications.get(row['id'])
        if review:
            row.update({key: review[key] for key in ('applicability', 'reachability', 'stimulusLegality')})
            row['classificationReview'] = review
    if gaps_only:
        # The cursor still advances over excluded cases in the scanned page.
        row_list = page['rows']
        page['rows'] = [row for row in row_list if row['applicability'] != 'excluded']
    for row in page['rows']:
        # A case ID identifies its selections across revisions. The evaluation
        # digest additionally binds the result to the snapshot and reviews.
        material = [model.snapshot_id, model.profile, digest, review_digest, row]
        row['evaluationDigest'] = sha256(json.dumps(material, sort_keys=True, ensure_ascii=False,
            separators=(',', ':')).encode('utf8')).hexdigest()
    if not include_evidence:
        return dict(page, tableId=table['id'], sourceKind='canonical' if formal else 'candidate',
                    snapshotId=model.snapshot_id, profileId=model.profile,
                    projectId=getattr(model, 'config', {}).get('projectId'),
                    reviewDigest=review_digest, previewDigest=digest)
    page_ids = {anchor for row in page['rows'] for cell in row['cells']
                for value in cell['expectationCandidates'] for anchor in value['sourceAnchorRefs']}
    page_ids.update(anchor for row in page['rows'] for anchor in row.get('classificationReview', {}).get('anchorRefs', ()))
    ids = ids & page_ids
    anchors = {}
    for key in ids:
        record = model.records.get(key)
        if not record or record["kind"] != "Anchor" or key not in model.resolved:
            continue
        anchors[key] = {"artifact": record["artifact"], "span": model.anchor_spans[key],
                        "hash": getattr(model.sources.get(record["artifact"]), "hash", None)}
    return dict(page, title=table["title"], sourceKind='canonical' if formal else 'candidate',
                tableId=table['id'], snapshotId=model.snapshot_id, profileId=model.profile,
                projectId=getattr(model, 'config', {}).get('projectId'),
                reviewDigest=review_digest,
                previewDigest=digest, anchors=anchors,
                relatedLinks=related_links(model, anchors),
                relatedPatterns=related_patterns(model, anchors),
                axes=[a["id"] for a in table["axes"]], outputs=[o["id"] for o in table["outputs"]],
                partitions={a["id"]: [p["id"] for p in a["partitions"]] for a in table["axes"]})
