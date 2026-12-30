"""Paged syntax-only RTL assignment inventory with registered trace overlaps."""
from bisect import bisect_left
from collections import defaultdict
from functools import cached_property

from rtl_candidate_search import RtlCandidateIndex
import reviews


def bounds(span):
    return ((span["startLine"], span["startColumn"]), (span["endLine"], span["endColumn"]))


def trace_spans(model):
    with model._rtl_trace_span_lock:
        if model._rtl_trace_spans is not None:
            return model._rtl_trace_spans
        grouped = defaultdict(list)
        for key in model.valid_traces:
            trace = model.records[key]
            if trace.get("relation") != "implemented_by" or model.profile not in trace.get("scope", ()):
                continue
            artifact = trace["to"]["id"]
            for ref in trace["anchors"]:
                anchor = ref["anchorId"]
                if anchor not in model.resolved or model.records[anchor].get("artifact") != artifact:
                    continue
                start, end = bounds(model.anchor_spans[anchor])
                grouped[artifact].append((start, end, key))
        result = {}
        for artifact, rows in grouped.items():
            rows.sort()
            maximum, ends = (0, 0), []
            for _, end, _ in rows:
                maximum = max(maximum, end)
                ends.append(maximum)
            result[artifact] = (tuple(r[0] for r in rows), tuple(ends), tuple(rows))
        model._rtl_trace_spans = result
        return result


def overlaps(index, span, limit=8, scan_limit=4096):
    if not index:
        return [], False
    starts, max_ends, rows = index
    start, end = bounds(span)
    i = bisect_left(starts, end) - 1
    found, scanned = set(), 0
    while i >= 0 and max_ends[i] > start:
        if scanned >= scan_limit:
            return sorted(found), True
        a, b, key = rows[i]
        if b > start:
            found.add(key)
            if len(found) > limit:
                return sorted(found)[:limit], True
        i -= 1
        scanned += 1
    return sorted(found), False


def search_coverage(level, diagnostics, module_resolved):
    """Completeness is limited to indexed module syntax, never specification coverage."""
    reasons = []
    if level not in ('L1', 'L1-selective'):
        reasons.append('syntax_index_incomplete')
    if diagnostics:
        reasons.append('parser_diagnostics')
    if not module_resolved:
        reasons.append('module_missing_or_ambiguous')
    return dict(status='INCOMPLETE' if reasons else 'COMPLETE_WITHIN_SCOPE', reasons=reasons,
                scope='selected_module_syntax_writes', specificationSearch='NOT_PERFORMED',
                elaboration='NOT_PERFORMED')


def link_search_state(links, truncated, coverage):
    if truncated:
        return 'PARTIAL_LINKS' if links else 'INCOMPLETE'
    if links:
        return 'REGISTERED_OVERLAPS'
    return 'NO_REGISTERED_OVERLAP' if coverage['status'] == 'COMPLETE_WITHIN_SCOPE' else 'INCOMPLETE'


class Inventory:
    def __init__(self, model, artifact, module):
        parsed = model.sv_module_index(artifact, module)
        index = model.rtl_candidate_indexes.get_or_build((artifact, module), lambda:
            RtlCandidateIndex(parsed, artifact, model.snapshot_id, model.profile, module))
        self.index = index
        self.level = index.level
        self.diagnostics = index.diagnostics
        modules = parsed.modules.get(module, ())
        self.module_resolved = len(modules) == 1 and isinstance(modules[0], dict)
        self.trace_index = trace_spans(model).get(artifact)
        self.by_module = index.by_module
        self.module = module

    @cached_property
    def nodes(self):
        # A signal lookup uses its own postings and need not enumerate every write.
        assignments = {}
        for (_, mode), entries in self.index.by_symbol.items():
            if mode != "write":
                continue
            for _, item in entries:
                assignments[(item["byteStart"], item["byteEnd"])] = item
        return tuple(assignments[k] for k in sorted(assignments))

    def signal_page(self, model, symbol, offset=0, limit=50):
        """Exact module-local write postings, with registered requirement overlaps."""
        entries = self.by_module.get((symbol, "write", self.module), ())
        if type(offset) is not int or not 0 <= offset <= len(entries) or not 1 <= limit <= 50:
            raise ValueError("Invalid signal cursor")
        rows, requirements, links_by_trace = [], {}, {}
        coverage = search_coverage(self.level, getattr(self, 'diagnostics', ()), getattr(self, 'module_resolved', False))
        for _, item in entries[offset:offset + limit]:
            keys, truncated = overlaps(self.trace_index, item["span"])
            links = []
            for key in keys:
                if key in links_by_trace:
                    links.append(links_by_trace[key])
                    continue
                trace = model.records[key]
                rid = trace["from"]["id"]
                if rid not in requirements:
                    req = model.records.get(rid, {})
                    statement = req.get("statement") or ""
                    anchors = []
                    for aid in req.get("sourceAnchors", ()):
                        anchor = model.records.get(aid, {})
                        artifact = model.sources.get(anchor.get("artifact"))
                        if aid in model.resolved and artifact and aid in model.anchor_spans:
                            anchors.append(dict(artifactId=anchor["artifact"], hash=artifact.hash,
                                                span=model.anchor_spans[aid]))
                            if len(anchors) == 5:
                                break
                    requirements[rid] = dict(requirementId=rid, title=req.get("title"),
                        statement=statement[:4096], statementTruncated=len(statement) > 4096,
                        anchors=anchors[:4], anchorsTruncated=len(anchors) > 4)
                link = dict(traceId=key, **requirements[rid],
                            reviewState=reviews.describe(model, trace, include_digest=False)["reviewState"])
                links_by_trace[key] = link
                links.append(link)
            rows.append(dict(symbol=item["symbol"], span=item["span"], links=links, linksTruncated=truncated,
                             linkSearchState=link_search_state(links, truncated, coverage)))
        return dict(items=rows, total=len(entries), next=offset + limit if offset + limit < len(entries) else None,
                    analysisLevel=self.level, searchCoverage=coverage,
                    scope="module-local syntax writes; no elaboration or semantic proof")

    def page(self, model, offset, limit=50):
        if type(offset) is not int or not 0 <= offset <= len(self.nodes) or not 1 <= limit <= 50:
            raise ValueError("Invalid inventory cursor")
        rows, states = [], {}
        coverage = search_coverage(self.level, self.diagnostics, self.module_resolved)
        for item in self.nodes[offset:offset + limit]:
            keys, truncated = overlaps(self.trace_index, item["span"])
            links = []
            for key in keys:
                if key not in states:
                    trace = model.records[key]
                    states[key] = dict(traceId=key, requirementId=trace["from"]["id"],
                                       reviewState=reviews.describe(model, trace, include_digest=False)["reviewState"])
                links.append(states[key])
            rows.append(dict(symbol=item["symbol"], span=item["span"], kind=item["kind"],
                             links=links, linksTruncated=truncated,
                             linkSearchState=link_search_state(links, truncated, coverage)))
        return dict(items=rows, total=len(self.nodes), next=offset + limit if offset + limit < len(self.nodes) else None,
                    analysisLevel=self.level, diagnostics=list(self.diagnostics)[:20], searchCoverage=coverage,
                    scope="module syntax only; no elaboration or specification completeness proof")
