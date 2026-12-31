from pathlib import Path
import copy
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import spec_coverage_ledger as L

SPEC = """# FIFO
FIFOはFullでない場合にWrite要求を受理する。ただし、Reset中はWrite要求を受理しない。

| 信号 | 意味 |
|---|---|
| full | 満杯 |

```
wr_en -> ptr
```
Reset中はWrite要求を受理しない
Reset中はWrite要求を受理しない
"""


def ledger(persp=('NORMAL', 'RESET')):
    doc = L.decompose(SPEC, 'spec', 'r1')
    return doc, L.new_ledger([doc], persp)


def result(led, sid, p, **kw):
    base = dict(source_id=sid, source_revision='r1', perspective=p, status='NO_REQUIREMENT', reason='none')
    base.update(kw)
    L.claim(led, sid, p)
    return L.submit_result(led, base)


class Tests(unittest.TestCase):
    def test_hash_prefix_without_heading_space_is_preserved(self):
        result = L.decompose("#define DEPTH 4\nnext line\n# Heading", "spec", "r1")
        self.assertEqual([e["kind"] for e in result["elements"]], ["paragraph", "heading"])
        self.assertEqual(result["elements"][0]["text"], "#define DEPTH 4\nnext line")

    def test_decomposition_is_total_stable_and_id_unique(self):
        doc = L.decompose(SPEC, 'spec', 'r1')
        kinds = [e['kind'] for e in doc['elements']]
        self.assertEqual(kinds, ['heading', 'paragraph', 'table', 'code', 'paragraph'])
        self.assertEqual([e['sourceId'] for e in doc['elements']],
                         [e['sourceId'] for e in L.decompose(SPEC, 'spec', 'r2')['elements']])
        self.assertEqual(len({e['sourceId'] for e in doc['elements']}), 5)
        self.assertEqual(doc['elements'][2]['text'].count('\n'), 2)       # table not cut
        dup = L.decompose('a\n\n# h\n\na', 'd', 'r')['elements']
        self.assertEqual(len({e['sourceId'] for e in dup}), 3)
        with self.assertRaises(ValueError):
            L.decompose('x', '', 'r')

    def test_ledger_is_full_product_and_starts_pending(self):
        doc, led = ledger()
        self.assertEqual(len(led['items']), 10)
        cov = L.coverage(led)
        self.assertEqual(cov['perspective'], dict(numerator=0, denominator=10))
        self.assertFalse(L.closure(led)['closed'])
        self.assertEqual(len(L.PERSPECTIVES), 30)

    def test_empty_or_unsupported_output_is_not_done(self):
        doc, led = ledger()
        sid = doc['elements'][1]['sourceId']
        L.claim(led, sid, 'RESET')
        base = dict(source_id=sid, source_revision='r1', perspective='RESET')
        bad = [dict(base, status='EXTRACTED', requirements=[]), dict(base, status='NO_REQUIREMENT'),
               dict(base, status='PARTIAL'), dict(base, status='DONE'), dict(base, status='UNCERTAIN'),
               dict(base, status='EXTRACTED', requirements=[dict(
                   requirement_id='R', source_quote='存在しない文', condition='c', expected_behavior='e',
                   classification='EXPLICIT')]), dict(base, status='NO_REQUIREMENT', reason='x', source_revision='r0')]
        for b in bad:
            with self.assertRaises(ValueError, msg=b):
                L.submit_result(led, b)
        self.assertEqual(led['items'][f'{sid}|RESET']['status'], 'RUNNING')

    def test_extraction_with_quote_and_review_is_independent(self):
        doc, led = ledger()
        sid = doc['elements'][1]['sourceId']
        req = dict(requirement_id='REQ-1', source_quote='Reset中はWrite要求を受理しない', condition='reset_active',
                   expected_behavior='write_accept == 0', classification='EXPLICIT')
        result(led, sid, 'RESET', status='EXTRACTED', requirements=[req], reason=None)
        self.assertEqual(L.coverage(led)['review'], dict(numerator=0, denominator=1))
        L.mark_review(led, sid, 'RESET', 'reviewerA')
        self.assertEqual(L.coverage(led)['review'], dict(numerator=1, denominator=1))
        with self.assertRaises(ValueError):
            L.mark_review(led, sid, 'NORMAL', 'x')           # still PENDING
        self.assertEqual(led['items'][f'{sid}|RESET']['status'], 'EXTRACTED')

    def test_partial_truncation_is_requeued_and_blocks_closure(self):
        doc, led = ledger(('RESET',))
        sid = doc['elements'][1]['sourceId']
        result(led, sid, 'RESET', status='PARTIAL', unprocessed_ranges=[[40, 80]], reason=None)
        tasks = L.plan_tasks(led, 5000)
        self.assertIn(sid, tasks[0]['sourceIds'])
        self.assertEqual(L.closure(led)['remaining']['partial'], [f'{sid}|RESET'])

    def test_interrupted_running_entries_resume(self):
        doc, led = ledger(('RESET',))
        sid = doc['elements'][0]['sourceId']
        L.claim(led, sid, 'RESET')
        with self.assertRaises(ValueError):
            L.claim(led, sid, 'RESET')
        with tempfile.TemporaryDirectory() as d:
            p = str(Path(d) / 'l.json')
            L.save(led, p)
            led2 = L.load(p)
        self.assertEqual(L.release_interrupted(led2), 1)
        self.assertEqual(led2['items'][f'{sid}|RESET']['status'], 'PENDING')

    def test_task_planning_bounds_and_never_cuts_elements(self):
        doc, led = ledger(('RESET',))
        tasks = L.plan_tasks(led, max_tokens=30, max_sources=2)
        planned = [s for t in tasks for s in t['sourceIds']]
        self.assertEqual(sorted(planned), sorted(led['sources']))
        self.assertTrue(all(len(t['sourceIds']) <= 2 for t in tasks))
        for t in tasks:
            if len(t['sourceIds']) > 1:
                self.assertLessEqual(t['tokens'], 30)
        self.assertTrue(any(t['oversize'] for t in L.plan_tasks(led, max_tokens=1)))

    def test_full_run_closes_only_after_all_reviewed(self):
        doc, led = ledger(('NORMAL',))
        for e in doc['elements']:
            result(led, e['sourceId'], 'NORMAL', status='NOT_APPLICABLE', reason='term only')
        self.assertEqual(L.coverage(led)['source'], dict(numerator=5, denominator=5))
        self.assertFalse(L.closure(led)['closed'])       # review outstanding
        for e in doc['elements']:
            L.mark_review(led, e['sourceId'], 'NORMAL', 'h')
        self.assertTrue(L.closure(led)['closed'])
        self.assertNotIn('total', L.coverage(led))

    def test_spec_revision_marks_changed_elements_stale_and_adds_new(self):
        doc, led = ledger(('NORMAL',))
        new = L.decompose(SPEC.replace('満杯', '満杯状態'), 'spec', 'r2')
        before = set(led['sources'])
        L.apply_revision(led, new)
        stale = {s for s, v in led['sources'].items() if v['stale']}
        self.assertEqual(len(stale), 1)
        self.assertEqual(len(led['sources']), len(before) + 1)
        self.assertEqual(L.coverage(led)['perspective']['denominator'], 5)
        with self.assertRaises(ValueError):
            L.claim(led, next(iter(stale)), 'NORMAL')

    def test_simulation_matches_specified_example_and_rejects_out_of_range(self):
        self.assertEqual(L.simulate(), dict(sourceTokens=400000, tasks=200, aiCalls=600, totalSourceTokens=1200000))
        for bad in (dict(pages=75), dict(tokens_per_page=250), dict(main_tokens=3000), dict(passes=4)):
            with self.assertRaises(ValueError):
                L.simulate(**bad)


if __name__ == '__main__':
    unittest.main()
