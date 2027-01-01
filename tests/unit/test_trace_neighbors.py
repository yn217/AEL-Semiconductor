from collections import defaultdict
from types import SimpleNamespace
import secrets
import threading
import unittest

from sael.server.api_read import View
from sael.traceability.trace_neighbors import neighbors, NODE_LIMIT, SCAN_LIMIT


def fixture(count=1200):
    v = View.__new__(View)
    v.snapshot, v.key, v.lock = "S", secrets.token_bytes(32), threading.Lock()
    v.records = {"REQ": dict(id="REQ", kind="Requirement", title="Requirement", sourceAnchors=["ANC"]),
                 "ANC": dict(id="ANC", kind="Anchor", artifact="DOC", snapshot=dict(span=dict(startLine=1)))}
    v.outgoing, v.incoming = defaultdict(list), defaultdict(list)
    traces = []
    for n in range(count):
        target, tid = "CHECK-%04d" % n, "TR-%04d" % n
        v.records[target] = dict(id=target, kind="VerificationPattern", title=target)
        trace = dict(id=tid, kind="Trace", relation="verified_by", role="primary",
                     anchors=[dict(anchorId="ANC")], **{"from": dict(id="REQ"), "to": dict(id=target)})
        traces.append(trace)
        v.records[tid] = trace
        v.outgoing["REQ"].append(trace)
        v.incoming[target].append(trace)
    v.denied, v.reviewed = set(), set()
    v.model = SimpleNamespace(profile="P", valid_traces={t["id"] for t in traces}, reviews={}, diagnostics=[],
                              resolved={"ANC"}, anchor_spans={"ANC": dict(startLine=1)}, by_kind={"Trace": traces})
    v.typed_components = {}
    return v


class TraceNeighborTest(unittest.TestCase):
    def test_source_field_filter_precedes_paging(self):
        v = fixture(3)
        v.records['TR-0002']['from']['fieldId'] = 'AC-2'
        page, cursor = neighbors(v, dict(entity='REQ', field='AC-2', mode='sources'), limit=1)
        self.assertEqual([s['traceId'] for s in page['sources']], ['TR-0002'])
        self.assertIsNone(cursor)
        self.assertEqual(page['remainingCandidates'], 0)

    def test_ambiguous_anchor_is_visible_even_when_another_span_resolves(self):
        v = fixture(1)
        trace = v.records['TR-0000']
        trace.update(rationale='reason', anchors=[dict(anchorId='ANC', role='primary', order=0),
                                                dict(anchorId='ANC2', role='output', order=1)])
        v.records['ANC2'] = dict(id='ANC2', kind='Anchor', artifact='DOC')
        v.model.valid_traces = set()
        v.model.anchor_spans = {'ANC': dict(startLine=1)}
        v.model.ambiguous_anchors = {'ANC2'}
        self.assertEqual(v._link(trace, False, [])['resolutionState'], 'ambiguous')
        v.model.ambiguous_anchors.clear()
        self.assertEqual(v._link(trace, False, [])['resolutionState'], 'partial')

    def test_edges_preserve_recorded_reason_and_missing_reason(self):
        v = fixture(2)
        v.records['TR-0000']['rationale'] = '受付条件を確認'
        page, _ = neighbors(v, dict(entity='REQ'))
        self.assertEqual(page['edges'][0]['rationale'], '受付条件を確認')
        self.assertEqual(page['edges'][1]['rationale'], '')

    def test_bounded_pages_preserve_real_edges_and_signed_cursor(self):
        v = fixture()
        params = dict(snapshot="S", profile="P", entity="REQ", limit="500")
        status, envelope = v.get("/api/v1/trace-neighbors", params)
        self.assertEqual(status, 200)
        first = envelope["data"]
        self.assertLessEqual(len(first["nodes"]), NODE_LIMIT)
        self.assertLessEqual(len(first["edges"]), 100)
        self.assertTrue(first["partial"])
        self.assertTrue(all(e["direct"] for e in first["edges"]))
        status, second = v.get("/api/v1/trace-neighbors", dict(params, cursor=envelope["nextCursor"]))
        self.assertEqual(status, 200)
        self.assertNotEqual(first["edges"][0]["traceId"], second["data"]["edges"][0]["traceId"])
        status, _ = v.get("/api/v1/trace-neighbors", dict(params, entity="CHECK-0001", cursor=envelope["nextCursor"]))
        self.assertEqual(status, 400)

    def test_sparse_filter_bounds_scan_and_sources_are_separate(self):
        v = fixture()
        page, cursor = neighbors(v, dict(entity="REQ", relations="not_present"))
        self.assertEqual(page["edges"], [])
        self.assertEqual(cursor, SCAN_LIMIT)
        self.assertTrue(page["partial"])
        source, cursor = neighbors(v, dict(entity="REQ", mode="sources"))
        self.assertIsNotNone(cursor)  # distinct trace relations retain their own ranges
        self.assertEqual(source["sources"][0]["anchor"]["id"], "ANC")
        v.denied.add("ANC")
        self.assertEqual(neighbors(v, dict(entity="REQ", mode="sources"))[0]["sources"], [])

    def test_reverse_and_field_filter_do_not_invent_edges(self):
        v = fixture(2)
        page, cursor = neighbors(v, dict(entity="CHECK-0001", direction="in"))
        self.assertIsNone(cursor)
        self.assertEqual([e["traceId"] for e in page["edges"]], ["TR-0001"])
        page, _ = neighbors(v, dict(entity="REQ", field="CP-01"))
        self.assertEqual(page["edges"], [])
        v.denied.add("CHECK-0001")
        page, _ = neighbors(v, dict(entity="REQ"))
        self.assertEqual([e["traceId"] for e in page["edges"]], ["TR-0000"])

    def test_self_loop_between_fields_is_visible_from_either_field(self):
        v = fixture(0)
        trace = dict(id="TR-LOOP", relation="verified_by", role="primary", anchors=[],
                     **{"from": dict(id="REQ", fieldId="A"), "to": dict(id="REQ", fieldId="B")})
        v.outgoing["REQ"].append(trace)
        v.incoming["REQ"].append(trace)
        v.model.valid_traces.add("TR-LOOP")
        for field in ("A", "B"):
            result, _ = neighbors(v, dict(entity="REQ", field=field))
            self.assertEqual([e["traceId"] for e in result["edges"]], ["TR-LOOP"])

    def test_source_ranges_keep_trace_order_roles_and_unresolved_state(self):
        v = fixture(1)
        trace = v.records['TR-0000']
        trace.update(rationale='受付条件', anchors=[dict(anchorId='ANC2', role='effect', order=1),
                                                  dict(anchorId='ANC', role='condition', order=0)])
        trace['from']['fieldId'] = 'CP-1'
        v.records['ANC2'] = dict(id='ANC2', kind='Anchor', artifact='DOC2', snapshot=dict(span=dict(startLine=8)))
        v.model.ambiguous_anchors = {'ANC2'}
        page, _ = neighbors(v, dict(entity='REQ', field='CP-1', mode='sources'))
        self.assertEqual([(s['traceId'], s['role'], s['order']) for s in page['sources']],
                         [('TR-0000', 'condition', 0), ('TR-0000', 'effect', 1)])
        self.assertEqual(page['sources'][1]['resolutionState'], 'ambiguous')
        self.assertFalse(page['sources'][1]['anchor']['valid'])
        self.assertNotIn('span', page['sources'][1]['anchor']['snapshot'])
        self.assertEqual(page['sources'][0]['rationale'], '受付条件')

    def test_selected_trace_sources_do_not_mix_other_incident_traces(self):
        v = fixture(2)
        v.records['ANC2'] = dict(id='ANC2', kind='Anchor', artifact='DOC2', snapshot={})
        v.model.resolved.add('ANC2')
        v.model.anchor_spans['ANC2'] = dict(startLine=12, startColumn=1, endLine=12, endColumn=4)
        v.records['TR-0001']['anchors'] = [dict(anchorId='ANC2', role='output', order=0)]
        page, cursor = neighbors(v, dict(entity='TR-0001', mode='sources'))
        self.assertIsNone(cursor)
        self.assertEqual([(s['traceId'], s['anchor']['artifact']) for s in page['sources']], [('TR-0001', 'DOC2')])

    def test_source_uses_resolved_span_without_mutating_record(self):
        v = fixture(0)
        v.model.anchor_spans["ANC"] = dict(startLine=42, endLine=43, startColumn=1, endColumn=9)
        result, _ = neighbors(v, dict(entity="REQ", mode="sources"))
        self.assertEqual(result["sources"][0]["anchor"]["snapshot"]["span"], v.model.anchor_spans["ANC"])
        self.assertEqual(v.records["ANC"]["snapshot"]["span"], dict(startLine=1))


if __name__ == "__main__":
    unittest.main()
