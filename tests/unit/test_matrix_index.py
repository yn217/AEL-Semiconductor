"""Focused pagination checks for the large-snapshot traceability matrix."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import json
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from browse import BrowseIndex
from model_loader import load
from serve import display_records
from matrix_index import MatrixBusy, MatrixCancelled, MatrixIndex, MatrixSearches
from matrix_scale import fixture


class MatrixIndexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        model = load(ROOT / "examples/sync_fifo")
        cls.index = BrowseIndex(display_records(model))
        cls.profile = model.profile

    def page(self, **query):
        return self.index.matrix_page(self.profile, **query)

    def test_pagination_and_filters(self):
        first = self.page(size=2, ticket=21)
        self.assertEqual(first["ticket"], 21)
        self.assertEqual(first["start"], 0)
        self.assertLessEqual(len(first["items"]), 2)
        self.assertGreater(first["total"], 2)
        second = self.page(start=2, size=2, ticket=22)
        row_key = lambda row: (row["req"]["id"], row["ac"]["id"], row["ob"]["id"] if row["ob"] else None)
        self.assertNotEqual(row_key(first["items"][0]), row_key(second["items"][0]))
        narrowed = self.page(term="禁止", size=100)
        self.assertLess(narrowed["total"], first["total"])
        self.assertGreater(narrowed["total"], 0)
        filtered = self.page(flag="義務未登録", size=100)
        self.assertTrue(all("義務未登録" in row["flags"] for row in filtered["items"]))

    def test_bounds(self):
        with self.assertRaises(ValueError):
            self.page(size=101)
        with self.assertRaises(ValueError):
            self.page(start=-1)
        with self.assertRaises(ValueError):
            self.index.reverse_many(["ANC-SPEC-003-A"], size=101)

    def test_batched_reverse_pages(self):
        anchors = self.index.records["REQ-FIFO-003-A"]["sourceAnchors"]
        expected = sorted({owner for anchor in anchors for owner in self.index.reverse(anchor)})
        first = self.index.reverse_many(anchors, size=1)
        second = self.index.reverse_many(anchors, start=1, size=1)
        self.assertEqual(first["total"], len(expected))
        self.assertEqual(first["items"], expected[:1])
        self.assertEqual(second["items"], expected[1:2])

    def test_requirement_catalog_hydrates_details_on_demand(self):
        requirements = [row for row in self.index.catalog if row.get("kind") == "Requirement"]
        self.assertEqual([row["id"] for row in requirements], sorted(row["id"] for row in requirements))
        compact = next(row for row in requirements if row["id"] == "REQ-FIFO-003-A")
        self.assertTrue({"id", "kind", "title"} <= set(compact))
        self.assertFalse({"statement", "acceptance", "sourceAnchors", "applicability"} & set(compact))
        hydrated = next(row for row in self.index.window("REQ-FIFO-003-A")["records"]
                        if row.get("id") == "REQ-FIFO-003-A")
        self.assertTrue(hydrated["acceptance"])
        self.assertTrue(hydrated["sourceAnchors"])

    def test_acceptance_scoped_trace_details_and_search(self):
        profile, records = fixture(1, 0)
        for field in ("AC-0", "AC-1"):
            records.append({"id": "TRACE-" + field, "kind": "Trace", "reviewState": "proposed",
                            "scope": [profile], "from": {"id": "REQ-0000000", "fieldId": field},
                            "to": {"id": "ART"}, "relation": "implemented_by",
                            "anchors": [{"anchorId": "A"}]})
        index = MatrixIndex(records, profile)
        page = index.page(term="TRACE-AC-0")
        self.assertEqual(page["total"], 1)
        self.assertEqual(page["items"][0]["ac"]["id"], "AC-0")
        self.assertFalse(any("TRACE-AC-1" in line for line in page["items"][0]["details"]))

    def test_proposed_and_stale_links_do_not_satisfy_requirements(self):
        profile, records = fixture(1, 1)
        trace = next(r for r in records if r['kind'] == 'Trace')
        for state in ('proposed', 'stale', 'approved'):
            trace['reviewState'] = state
            row = MatrixIndex(records, profile).page(size=1)['items'][0]
            self.assertEqual(bool(row['counts'].get('rtl')), state == 'approved')
            self.assertEqual('RTL 不足' in row['flags'], state != 'approved')
            self.assertTrue(any(state in detail for detail in row['details']))
        next(r for r in records if r['kind'] == 'Anchor')['valid'] = False
        row = MatrixIndex(records, profile).page(size=1)['items'][0]
        self.assertFalse(row['counts'].get('rtl'))
        self.assertIn('範囲未解決', row['flags'])

    def test_candidate_rtl_link_is_shown_apart_from_missing_rtl(self):
        profile, records = fixture(1, 1)
        trace = next(r for r in records if r['kind'] == 'Trace')
        flags = lambda: MatrixIndex(records, profile).page(size=1)['items'][0]['flags']
        trace['reviewState'] = 'proposed'
        self.assertIn('RTL 不足', flags())
        self.assertIn('RTL 候補のみ', flags())
        trace['reviewState'] = 'approved'
        self.assertNotIn('RTL 不足', flags())
        self.assertNotIn('RTL 候補のみ', flags())
        records.remove(trace)
        self.assertIn('RTL 不足', flags())
        self.assertNotIn('RTL 候補のみ', flags())

    def test_approved_implementation_without_source_range_is_unresolved(self):
        profile, records = fixture(1, 1)
        trace = next(r for r in records if r['kind'] == 'Trace')
        trace.update(reviewState='approved', anchors=[])
        row = MatrixIndex(records, profile).page(size=1)['items'][0]
        self.assertFalse(row['counts'].get('rtl'))
        self.assertIn('RTL 不足', row['flags'])
        self.assertIn('範囲未解決', row['flags'])
        self.assertEqual(row['implementation'][0]['state'], 'unresolved')
        if shutil.which('node'):
            script = """const chunks=[];for await(const c of process.stdin)chunks.push(c);
              const {records,profile}=JSON.parse(Buffer.concat(chunks));
              const {matrixQuery}=await import(process.argv[1]);
              const row=matrixQuery(records,profile)({term:'',start:0,size:1,ticket:1}).items[0];
              console.log(JSON.stringify({flags:[...row.flags],implementation:row.implementation,counts:[...row.counts]}));"""
            module = (ROOT / 'viewer/features/trace-graph/matrix-data.js').as_uri()
            result = subprocess.run(['node', '--input-type=module', '-e', script, module],
                input=json.dumps(dict(records=records, profile=profile)), text=True, encoding='utf8',
                capture_output=True, check=True, timeout=30)
            browser = json.loads(result.stdout)
            self.assertEqual(set(browser['flags']), set(row['flags']))
            self.assertEqual(browser['implementation'], row['implementation'])
            self.assertFalse(dict(browser['counts']).get('rtl'))

    @unittest.skipUnless(shutil.which('node'), 'Node is required for viewer state checks')
    def test_implementation_state_labels_distinguish_review_and_missing(self):
        module = (ROOT / 'viewer/features/trace-graph/matrix-evidence.mjs').as_uri()
        script = """import assert from 'node:assert/strict';
          const {implementationState:f}=await import(process.argv[1]);
          assert.equal(f([]),'未リンク');
          assert.equal(f([{state:'candidate',reviewState:'proposed'}]),'候補');
          assert.equal(f([{state:'confirmed',reviewState:'approved'}]),'関連承認済み');
          assert.equal(f([{state:'unresolved',reviewState:'stale'}]),'変更後要レビュー');
          assert.equal(f([{state:'unresolved',reviewState:'approved'}]),'範囲未解決（欠損）');
          assert.equal(f([{state:'confirmed'},{state:'candidate'},{state:'unresolved',reviewState:'stale'}]),
            '関連承認済み / 変更後要レビュー / 候補');"""
        subprocess.run(['node', '--input-type=module', '-e', script, module], check=True, timeout=30)

    def test_approved_but_unresolved_verification_links_do_not_cover(self):
        profile, records = fixture(1, 0)
        req = next(r for r in records if r['kind'] == 'Requirement')
        req['requiredRelations'] = ['verified_by']
        obligation = next(r for r in records if r['kind'] == 'VerificationObligation')
        records.append({'id': 'VP', 'kind': 'VerificationPattern', 'profiles': [profile],
                        'expected': [{'id': 'CP', 'expected': 'read', 'obligationRefs': [obligation['id']]}]})
        for tid, owner, field, target, relation in (
                ('V', req['id'], 'AC-0', 'VP', 'verified_by'),
                ('O', 'VP', 'CP', 'ART', 'observed_by')):
            records.append({'id': tid, 'kind': 'Trace', 'reviewState': 'approved', 'scope': [profile],
                            'from': {'id': owner, 'fieldId': field}, 'to': {'id': target},
                            'relation': relation, 'anchors': [{'anchorId': 'A'}]})
        anchor = next(r for r in records if r['kind'] == 'Anchor')
        for valid in (True, False):
            anchor['valid'] = valid
            row = MatrixIndex(records, profile).page(size=1)['items'][0]
            self.assertEqual('パターン未リンク' in row['flags'], not valid)
            self.assertEqual('観測未リンク' in row['flags'], not valid)

    def test_candidate_pattern_link_is_shown_apart_from_missing_link(self):
        profile, records = fixture(1, 0)
        req = next(r for r in records if r['kind'] == 'Requirement')
        req['requiredRelations'] = ['verified_by']
        obligation = next(r for r in records if r['kind'] == 'VerificationObligation')
        records.append({'id': 'VP', 'kind': 'VerificationPattern', 'profiles': [profile],
                        'expected': [{'id': 'CP', 'expected': 'read', 'obligationRefs': [obligation['id']]}]})
        link = {'id': 'V', 'kind': 'Trace', 'reviewState': 'proposed', 'scope': [profile],
                'from': {'id': req['id'], 'fieldId': 'AC-0'}, 'to': {'id': 'VP'},
                'relation': 'verified_by', 'anchors': [{'anchorId': 'A'}]}
        next(r for r in records if r['kind'] == 'Anchor')['valid'] = True
        flags = lambda: MatrixIndex(records, profile).page(size=1)['items'][0]['flags']
        self.assertIn('パターン未リンク', flags())
        self.assertNotIn('パターン候補のみ', flags())
        records.append(link)
        self.assertIn('パターン候補のみ', flags())
        self.assertNotIn('パターン未リンク', flags())
        link['reviewState'] = 'approved'
        self.assertNotIn('パターン候補のみ', flags())
        self.assertNotIn('パターン未リンク', flags())
        next(r for r in records if r['kind'] == 'Anchor')['valid'] = False
        self.assertIn('パターン未リンク', flags())
        self.assertNotIn('パターン候補のみ', flags())

    def test_evidence_requires_current_executed_real_run(self):
        profile, records = fixture(1, 0)
        obligation = next(r for r in records if r['kind'] == 'VerificationObligation')
        records.append({'id': 'VP', 'kind': 'VerificationPattern', 'profiles': [profile],
                        'expected': [{'id': 'CP', 'expected': 'read', 'obligationRefs': [obligation['id']]}]})
        run = {'id': 'RUN', 'kind': 'EvidenceRun', 'runId': 'RUN', 'profileId': profile,
               'provenance': 'measured', 'freshness': 'current',
               'results': [{'patternId': 'VP', 'checkpointId': 'CP', 'status': 'pass', 'artifactId': 'ART',
                            'reason': 'test'}]}
        records.append(run)
        records.append({'id': 'LOG', 'kind': 'Artifact', 'artifactKind': 'log'})
        run['results'][0]['artifactId'] = 'LOG'
        for freshness, status, provenance, sufficient in (
                ('current', 'pass', 'measured', True), ('stale', 'pass', 'measured', False),
                ('current', 'not_run', 'measured', False), ('current', 'pass', 'synthetic', False),
                ('current', 'fail', 'measured', True)):
            run.update(freshness=freshness, provenance=provenance)
            run['results'][0]['status'] = status
            row = MatrixIndex(records, profile).page(size=1)['items'][0]
            self.assertEqual('証跡不足' not in row['flags'], sufficient)
        run.update(freshness='current', provenance='measured')
        run['results'][0].update(status='pass', artifactId='ART')
        row = MatrixIndex(records, profile).page(size=1)['items'][0]
        self.assertIn('証跡不足', row['flags'])

    def test_historical_failure_and_implementation_are_independent(self):
        profile, records = fixture(1, 1)
        trace = next(r for r in records if r['kind'] == 'Trace')
        trace['reviewState'] = 'approved'
        obligation = next(r for r in records if r['kind'] == 'VerificationObligation')
        records.extend([
            {'id': 'VP', 'kind': 'VerificationPattern', 'profiles': [profile],
             'expected': [{'id': 'CP', 'expected': 'read', 'obligationRefs': [obligation['id']]}]},
            {'id': 'OLD', 'kind': 'EvidenceRun', 'runId': 'old', 'profileId': profile,
             'provenance': 'imported', 'freshness': 'stale',
             'results': [{'patternId': 'VP', 'checkpointId': 'CP', 'status': 'fail', 'artifactId': 'ART', 'reason': 'old'}]},
            {'id': 'NEW', 'kind': 'EvidenceRun', 'runId': 'new', 'profileId': profile,
             'provenance': 'imported', 'freshness': 'current',
             'results': [{'patternId': 'VP', 'checkpointId': 'CP', 'status': 'pass', 'artifactId': 'ART', 'reason': 'new'}]},
        ])
        row = MatrixIndex(records, profile).page(size=1)['items'][0]
        self.assertNotIn('FAIL 記録', row['flags'])
        self.assertEqual(row['implementation'][0]['state'], 'confirmed')
        self.assertEqual([r['freshness'] for r in row['executionEvidence'][0]['runs']], ['stale', 'current'])
        records[-1]['results'][0]['status'] = 'fail'
        row = MatrixIndex(records, profile).page(size=1)['items'][0]
        self.assertIn('FAIL 記録', row['flags'])
        trace['reviewState'] = 'proposed'
        row = MatrixIndex(records, profile).page(size=1)['items'][0]
        self.assertEqual(row['implementation'][0]['state'], 'candidate')
        self.assertIn('FAIL 記録', row['flags'])

    def test_search_refinement_reuses_candidates(self):
        profile, records = fixture(20, 0)
        index = MatrixIndex(records, profile)
        with patch.object(index, "_details", wraps=index._details) as details:
            self.assertEqual(index.page(term="absent")["total"], 0)
            self.assertEqual(details.call_count, 40)
            self.assertEqual(index.page(term="absent-longer")["total"], 0)
            self.assertEqual(details.call_count, 40)
            self.assertEqual(index.page(term="absent")["total"], 0)
            self.assertEqual(details.call_count, 40)

    def test_unrelated_searches_reuse_detail_text_with_bounded_cache(self):
        profile, records = fixture(5, 0)
        index = MatrixIndex(records, profile)
        with patch.object(index, "_details", wraps=index._details) as details:
            first = index.page(term="missing-one")
            self.assertEqual(first["total"], 0)
            calls = details.call_count
            self.assertEqual(calls, len(index.rows))
            self.assertEqual(index.page(term="different-query")["total"], 0)
            self.assertEqual(details.call_count, calls)
            index._detail_char_limit = 1
            index._detail_text.clear()
            index._detail_chars = 0
            self.assertEqual(index.page(term="third-query")["total"], 0)
            self.assertLessEqual(index._detail_chars, 1)

    def test_search_singleflight_does_not_block_other_filters(self):
        profile, records = fixture(5, 0)
        index = MatrixIndex(records, profile)
        entered, release = Event(), Event()
        original = index._details

        def slow(row):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("search was not released")
            return original(row)

        with patch.object(index, "_details", side_effect=slow) as details:
            with ThreadPoolExecutor(max_workers=3) as pool:
                first = pool.submit(index.page, term="missing")
                try:
                    self.assertTrue(entered.wait(3))
                    second = pool.submit(index.page, term="missing")
                    independent = pool.submit(index.page, flag="no-such-flag")
                    self.assertEqual(independent.result(timeout=3)["total"], 0)
                finally:
                    release.set()
                self.assertEqual(first.result(timeout=5)["total"], 0)
                self.assertEqual(second.result(timeout=5)["total"], 0)
            self.assertEqual(details.call_count, 10)

    def test_search_slots_are_bounded_and_released(self):
        profile, records = fixture(2, 0)
        index = MatrixIndex(records, profile)
        entered = [Event(), Event()]
        release = Event()
        original = index._details

        def slow(row):
            from threading import current_thread
            slot = int(current_thread().name.rsplit("_", 1)[-1])
            entered[slot].set()
            if not release.wait(5):
                raise TimeoutError("search was not released")
            return original(row)

        with patch.object(index, "_details", side_effect=slow):
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(index.page, term=term) for term in ("missing-a", "missing-b")]
                try:
                    self.assertTrue(all(event.wait(3) for event in entered))
                    with self.assertRaises(MatrixBusy):
                        index.page(term="missing-c")
                finally:
                    release.set()
                for future in futures:
                    self.assertEqual(future.result(timeout=5)["total"], 0)
        self.assertEqual(index.page(term="missing-c")["total"], 0)

    def test_cancel_before_start_and_during_scan(self):
        searches = MatrixSearches()
        searches.cancel("early")
        with self.assertRaises(MatrixCancelled):
            searches.begin("early")
        cancel = searches.begin("running")
        profile, records = fixture(200, 0)
        index = MatrixIndex(records, profile)
        original = index._details
        calls = 0

        def cancel_during_scan(row):
            nonlocal calls
            calls += 1
            if calls == 1:
                searches.cancel("running")
            return original(row)

        with patch.object(index, "_details", side_effect=cancel_during_scan):
            with self.assertRaises(MatrixCancelled):
                index.page(term="missing", cancel=cancel)
        self.assertLessEqual(calls, 128)
        searches.finish("running")
        self.assertEqual(index.page(term="missing")["total"], 0)

    def test_cancel_during_initial_build_does_not_publish_partial_index(self):
        profile, records = fixture(100, 0)
        browse = BrowseIndex(records)
        cancel = browse.matrix_searches.begin("build")
        visited = 0
        original = browse.records

        class CancelingRecords(dict):
            def values(self):
                nonlocal visited
                for record in original.values():
                    visited += 1
                    if visited == 10:
                        cancel.set()
                    yield record

        browse.records = CancelingRecords(original)
        with self.assertRaises(MatrixCancelled):
            browse._matrix_page(profile, cancel, term="missing")
        self.assertLessEqual(visited, 129)
        self.assertIsNone(browse.matrix_index)
        browse.records = original
        self.assertGreater(browse.matrix_page(profile)["total"], 0)


if __name__ == "__main__":
    unittest.main()
