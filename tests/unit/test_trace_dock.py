import sys
import unittest
import random
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from browse import BrowseIndex


class TraceDockTest(unittest.TestCase):
    def test_multi_file_ranges_count_resolution_and_filter_independently(self):
        spans = [dict(startLine=line, endLine=line, startColumn=2, endColumn=7) for line in (2, 9, 20, 4)]
        rows = [dict(id='REQ', kind='Requirement', sourceAnchors=[]),
                dict(id='CHILD', kind='Requirement', parent='REQ', sourceAnchors=[]),
                dict(id='RTL', kind='Artifact', path='fifo.sv'), dict(id='SVA', kind='Artifact', path='fifo_assert.sv')]
        rows += [dict(id=f'A{i}', kind='Anchor', valid=True, artifact='RTL' if i < 3 else 'SVA',
                      snapshot=dict(span=span)) for i, span in enumerate(spans)]
        rows.append(dict(id='BAD', kind='Anchor', valid=False, artifact='RTL', snapshot=dict(span=spans[0])))
        rows += [dict(id='TR', kind='Trace', relation='implemented_by', reviewState='approved',
                      rationale='FIFO behavior', **{'from': {'id': 'REQ'}, 'to': {'id': 'RTL'}},
                      anchors=[dict(anchorId=f'A{i}', role='guard') for i in range(4)]),
                 dict(id='TR-C', kind='Trace', relation='implemented_by', reviewState='stale',
                      **{'from': {'id': 'CHILD'}, 'to': {'id': 'SVA'}},
                      anchors=[dict(anchorId='BAD', role='check'), dict(anchorId='MISSING', role='check')])]
        index = BrowseIndex(rows)
        page = index.trace_dock_page('REQ')
        self.assertEqual(page['rangeCounts']['all'], dict(resolved=4, unresolved=2))
        self.assertEqual(page['rangeCounts']['stale'], dict(resolved=0, unresolved=2))
        self.assertEqual(page['roleCounts']['all'], {'guard': 4, 'check': 2})
        self.assertEqual(page['roleCounts']['stale'], {'check': 2})
        self.assertEqual([(r['anchor']['artifact'], r['anchor']['snapshot']['span']) for r in page['items'][:4]],
                         [('RTL' if i < 3 else 'SVA', span) for i, span in enumerate(spans)])
        filtered = index.trace_dock_page('REQ', query='check', role='check')
        self.assertEqual(filtered['rangeCounts']['all'], dict(resolved=0, unresolved=2))
        self.assertIsNone(filtered['roleCounts'])

    def setUp(self):
        rows = [dict(id="REQ", kind="Requirement", sourceAnchors=[]),
                dict(id="CHILD", kind="Requirement", parent="REQ", sourceAnchors=[]),
                dict(id="ART", kind="Artifact", artifactKind="rtl", path="rtl.sv"),
                dict(id="ANC", kind="Anchor", valid=True, artifact="ART",
                     snapshot=dict(span=dict(startLine=1, endLine=1, startColumn=1, endColumn=2)))]
        for i in range(205):
            rows.append(dict(id=f"TR-{i}", kind="Trace", relation="implemented_by",
                             reviewState="stale" if i >= 100 else "approved",
                             **{"from": {"id": "CHILD"}, "to": {"id": "ART"}},
                             anchors=[dict(anchorId="ANC", role="guard")]))
        self.index = BrowseIndex(rows)

    def test_state_counts_cover_all_matching_ranges(self):
        page = self.index.trace_dock_page("REQ", 0, "stale")
        self.assertEqual(page["counts"]["all"], 205)
        self.assertEqual(page["counts"]["stale"], page["total"])
        filtered = self.index.trace_dock_page("REQ", 0, "all", "TR-204")
        self.assertEqual(filtered["counts"]["all"], filtered["total"])
        self.assertEqual(sum(filtered["counts"][state] for state in
                             ("approved", "proposed", "stale", "rejected")), filtered["total"])

    def test_filter_and_paging_include_inactive_without_affecting_follow(self):
        first = self.index.trace_dock_page("REQ", 0, "stale")
        second = self.index.trace_dock_page("REQ", 100, "stale")
        self.assertEqual(first["total"], 105)
        self.assertEqual(len(second["items"]), 5)
        self.assertEqual(second["items"][0]["owner"], "CHILD")
        self.assertEqual(self.index.trace_dock_page("REQ", 0, "stale")["items"], first["items"])
        self.assertEqual(self.index.trace_dock_page("REQ", 0, "all")["total"], 205)
        self.assertEqual(self.index.implementation("REQ")["direct"] +
                         self.index.implementation("REQ")["indirect"], 100)

    def test_deferred_and_reproposed_states_are_paged_and_listed(self):
        rows = [row for row in self.index.records.values() if row["kind"] != "Trace"]
        rows += [dict(id=f"TR-{state}", kind="Trace", relation="implemented_by", reviewState=state,
                      **{"from": {"id": "CHILD"}, "to": {"id": "ART"}},
                      anchors=[dict(anchorId="ANC", role="guard")])
                 for state in ("deferred", "reproposed")]
        index = BrowseIndex(rows)
        page = index.trace_dock_page("REQ", 0, "all")
        self.assertEqual((page["counts"]["deferred"], page["counts"]["reproposed"]), (1, 1))
        self.assertEqual(len(index.trace_dock_page("REQ", 0, "deferred")["items"]), 1)
        self.assertEqual(len(index.trace_dock_page("REQ", 0, "reproposed")["items"]), 1)
        self.assertEqual(index.review_trace_page(state="deferred")["total"], 1)
        self.assertEqual(index.review_trace_page(state="reproposed")["total"], 1)
        with self.assertRaises(ValueError):
            index.review_trace_page(state="unknown")

    def test_invalid_parameters(self):
        with self.assertRaises(ValueError):
            self.index.trace_dock_page("REQ", 0, "unknown")
        with self.assertRaises(ValueError):
            self.index.trace_dock_page("REQ", -1)
        with self.assertRaises(KeyError):
            self.index.trace_dock_page("MISSING")
        with self.assertRaises(ValueError):
            self.index.trace_dock_page("REQ", query="x" * 129)

    def test_invalid_dangling_trace_remains_inspectable(self):
        rows = [dict(id='REQ', kind='Requirement', sourceAnchors=[]),
                dict(id='TR-BROKEN', kind='Trace', relation='implemented_by', reviewState='invalid',
                     **{'from': {'id': 'REQ'}, 'to': {'id': 'ART-MISSING'}},
                     anchors=[dict(anchorId='ANC-MISSING', role='guard')])]
        index = BrowseIndex(rows)
        page = index.trace_dock_page('REQ')
        self.assertEqual((page['total'], page['counts']['invalid']), (1, 1))
        self.assertIsNone(page['items'][0]['anchor'])
        self.assertEqual(index.trace_dock_page('REQ', state='invalid', query='ART-MISSING')['total'], 1)
        self.assertEqual(index.trace_dock_page('REQ', state='approved')['total'], 0)
        self.assertEqual(index.review_trace_page(state='invalid')['total'], 1)
        self.assertEqual(index.review_trace_page(state='proposed')['total'], 0)

    def test_anchorless_trace_is_listed_as_unresolved_without_mutating_source(self):
        trace = dict(id='TR-EMPTY', kind='Trace', relation='implemented_by', reviewState='proposed',
                     **{'from': {'id': 'REQ'}, 'to': {'id': 'ART'}}, anchors=[])
        index = BrowseIndex([dict(id='REQ', kind='Requirement', sourceAnchors=[]), trace])
        page = index.trace_dock_page('REQ', state='proposed', query='TR-EMPTY')
        self.assertEqual((page['total'], page['counts']['proposed']), (1, 1))
        self.assertIsNone(page['items'][0]['anchor'])
        self.assertIsNone(page['items'][0]['ref']['anchorId'])
        self.assertEqual(trace['anchors'], [])
        self.assertEqual(index.trace_dock_page('REQ', state='approved')['total'], 0)

    def test_reason_search_and_empty_page_keep_state_counts(self):
        rows = list(self.index.records.values())
        rows = [dict(row, rationale='Unique acceptance justification') if row['id'] == 'TR-204' else row
                for row in rows]
        index = BrowseIndex(rows)
        page = index.trace_dock_page('REQ', 0, 'stale', 'justification')
        self.assertEqual((page['total'], page['items'][0]['trace']['id']), (1, 'TR-204'))
        empty = index.trace_dock_page('REQ', 0, 'approved', 'justification')
        self.assertEqual((empty['total'], empty['counts']['stale'], empty['counts']['all']), (0, 1, 1))
        self.assertEqual(index.trace_dock_page('REQ', 1000, 'stale', 'justification')['counts'], page['counts'])

    def test_search_filters_before_paging_and_combines_with_state(self):
        for query in ('RTL.SV', 'guard', 'ANC', 'TR-'):
            first = self.index.trace_dock_page('REQ', 0, 'stale', query)
            second = self.index.trace_dock_page('REQ', 100, 'stale', query)
            self.assertEqual(first['total'], 105)
            self.assertEqual(len(second['items']), 5)
        self.assertEqual(self.index.trace_dock_page('REQ', query='missing')['total'], 0)
        self.assertEqual(self.index.trace_dock_page('REQ', query='TR-204')['total'], 1)

    def test_search_seeks_filtered_refs_within_a_trace(self):
        rows = [dict(id='REQ', kind='Requirement', sourceAnchors=[]),
                dict(id='TR', kind='Trace', relation='implemented_by', reviewState='approved',
                     **{'from': {'id': 'REQ'}, 'to': {'id': 'ART'}},
                     anchors=[dict(anchorId=f'ANC-{i}', role='guard' if i % 3 == 0 else 'data')
                              for i in range(400)])]
        index = BrowseIndex(rows)
        with patch('browse.DOCK_CHECKPOINT_STRIDE', 7):
            expected = [f'ANC-{i}' for i in range(400) if i % 3 == 0]
            for start in (100, 3, 70, 0, 133):
                page = index.trace_dock_page('REQ', start, 'approved', 'GUARD')
                self.assertEqual(page['total'], len(expected))
                self.assertEqual([x['ref']['anchorId'] for x in page['items']], expected[start:start + 100])

    def test_inspector_metadata_preserves_target_and_provenance(self):
        item = self.index.trace_dock_page("REQ", 0)["items"][0]
        self.assertEqual(item["artifact"]["path"], "rtl.sv")
        self.assertEqual(item["trace"]["relation"], "implemented_by")
        self.assertEqual(item["trace"]["from"]["id"], "CHILD")
        self.assertEqual(item["trace"]["to"]["id"], "ART")
        self.assertEqual(item["ref"]["role"], "guard")

    def test_back_navigation_reuses_page_without_rewinding_cursor(self):
        first = self.index.trace_dock_page('REQ', 0, 'all')
        self.index.trace_dock_page('REQ', 100, 'all')
        cursor = self.index.dock_cursors['REQ', 'all']
        iterator, position = cursor['iterator'], cursor['position']
        self.assertEqual(self.index.trace_dock_page('REQ', 0, 'all'), first)
        self.assertIs(cursor['iterator'], iterator)
        self.assertEqual(cursor['position'], position)
        self.assertEqual(len(self.index.trace_dock_page('REQ', 200, 'all')['items']), 5)
        for start in range(20):
            self.index.trace_dock_page('REQ', start, 'all')
        self.assertLessEqual(len(cursor['pages']), 16)

    def test_sparse_seek_matches_all_states_and_multiple_refs(self):
        rng = random.Random(17)
        states = ('approved', 'proposed', 'stale', 'rejected')
        rows = [dict(id='REQ', kind='Requirement', sourceAnchors=[]),
                dict(id='CHILD', kind='Requirement', parent='REQ', sourceAnchors=[]),
                dict(id='ART', kind='Artifact', artifactKind='rtl', path='rtl.sv')]
        for i in range(180):
            rows.append(dict(id=f'TR-{i}', kind='Trace', relation='implemented_by',
                reviewState=rng.choice(states), **{'from': {'id': rng.choice(('REQ', 'CHILD'))},
                'to': {'id': 'ART'}}, anchors=[dict(anchorId=f'ANC-{j}', role='guard')
                for j in range(rng.randrange(1, 5))]))
        index = BrowseIndex(rows)
        with patch('browse.DOCK_CHECKPOINT_STRIDE', 7):
            for state in ('all', *states):
                expected = [(owner, trace['id'], ref['anchorId']) for owner in ('REQ', 'CHILD')
                    for trace in index.implementation_review_links.get(owner, ())
                    if state == 'all' or trace['reviewState'] == state for ref in trace['anchors']]
                for start in [len(expected), *rng.sample(range(len(expected)), 20), 0]:
                    page = index.trace_dock_page('REQ', start, state)
                    self.assertEqual(page['total'], len(expected))
                    self.assertEqual([(x['owner'], x['trace']['id'], x['ref']['anchorId']) for x in page['items']],
                                     expected[start:start + 100])

    def test_sparse_seek_does_not_read_all_preceding_traces(self):
        class Counted(list):
            reads = 0
            def __getitem__(self, key):
                self.reads += 1
                return super().__getitem__(key)

        with patch('browse.DOCK_CHECKPOINT_STRIDE', 7):
            self.index.trace_dock_page('REQ', 0, 'all')
            traces = Counted(self.index.implementation_review_links['CHILD'])
            self.index.implementation_review_links['CHILD'] = traces
            page = self.index.trace_dock_page('REQ', 190, 'all')
            self.assertEqual(len(page['items']), 15)
            self.assertLessEqual(traces.reads, 21)

    def test_requirement_source_pages_preserve_unresolved_anchors(self):
        refs = [f"SRC-{i}" for i in range(205)]
        rows = [dict(id="REQ", kind="Requirement", sourceAnchors=refs),
                dict(id="SPEC", kind="Artifact", path="specs/fifo.md")]
        rows.extend(dict(id=aid, kind="Anchor", valid=True, artifact="SPEC",
                         snapshot=dict(span=dict(startLine=i + 1, endLine=i + 1,
                                                 startColumn=1, endColumn=2)))
                    for i, aid in enumerate(refs[:-1]))
        index = BrowseIndex(rows)
        pages = [index.trace_dock_sources("REQ", start) for start in (0, 100, 200)]
        self.assertEqual([item["id"] for p in pages for item in p["items"]], refs)
        self.assertIsNone(pages[-1]["items"][-1]["anchor"])
        self.assertEqual(pages[1]["items"][0]["artifactPath"], "specs/fifo.md")
        self.assertEqual(pages[1]["items"][0]["anchor"]["snapshot"]["span"]["startLine"], 101)
        with self.assertRaises(ValueError):
            index.trace_dock_sources("REQ", 206)
        with self.assertRaises(KeyError):
            index.trace_dock_sources("MISSING")


if __name__ == "__main__":
    unittest.main()
