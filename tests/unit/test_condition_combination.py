import sys
import itertools
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from condition_combination import (FALSE, UNKNOWN, classify_output, constraints_eliminate_all, coverage,
                                   covering_array, symbolic_regions, resume_symbolic_region,
                                   domain_digest, domain_values, evaluate, evaluate_rows, exhaustive_chunk,
                                   expected_set_digest, mark_stale, numeric_boundary_values,
                                   occupancy_candidates, pairwise, resume_check, row_at, total_count)


class ConstraintEvidenceTest(unittest.TestCase):
    def test_unknown_constraint_is_not_satisfied_or_excluded(self):
        rows = [dict(assignments={'x': 1}), dict(assignments={'x': 0})]
        constraints = [dict(guard={'var': 'x'}, evidenceRef='C1'),
                       dict(guard={'var': 'missing'}, evidenceRef='C2')]
        result = evaluate_rows(rows, [], ['out'], iter(constraints))
        self.assertEqual([r['constraintState'] for r in result], ['UNKNOWN', 'EXCLUDED'])
        self.assertEqual(result[0]['unresolvedConstraints'], ['C2'])
        self.assertEqual(result[1]['excludedBy'], ['C1'])


def B(n):
    return dict(id=n, type='bool')


FIFO = [B('full'), B('rd_req'), B('wr_req'), B('reset')]
REQS = [
    dict(id='A', guard={'var': 'reset'}, effects={'write_accept': 0}, resource='fifo', time='t'),
    dict(id='B', guard={'and': [{'not': {'var': 'full'}}, {'not': {'var': 'reset'}}, {'var': 'wr_req'}]},
         effects={'write_accept': 1}, resource='fifo', time='t'),
]


def run():
    c = exhaustive_chunk(FIFO, 0, 10 ** 6)
    return c, evaluate_rows(c['rows'], REQS, ['write_accept'])


class T(unittest.TestCase):
    def test_symbolic_regions_partition_and_frontier(self):
        domains = [B(n) for n in 'abc']
        guards = [{'or': [{'var': 'a'}, {'var': 'b'}]}, {'not': {'var': 'c'}}]
        result = symbolic_regions(domains, guards)
        self.assertFalse(result['frontier'])
        for values in itertools.product((0, 1), repeat=3):
            assignment = dict(zip('abc', values))
            matches = [r for r in result['rowContexts'] if all(assignment[k] == v for k, v in r['fixed'].items())]
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]['guardValues'], [evaluate(g, assignment) == 'TRUE' for g in guards])
        limited = symbolic_regions(domains, guards, max_states=1)
        self.assertTrue(limited['frontier'])

    def test_symbolic_frontiers_resume_without_losing_or_repeating_assignments(self):
        domains = [B(n) for n in 'abcd']
        guards = [{'or': [{'var': 'a'}, {'var': 'b'}]}, {'not': {'var': 'd'}}]
        initial = symbolic_regions(domains, guards, max_states=1, max_regions=1)
        contexts = list(initial['rowContexts'])
        pending = [(f, initial['nodes']) for f in initial['frontier']]
        while pending:
            frontier, nodes = pending.pop()
            result = resume_symbolic_region(domains, frontier, nodes, max_states=100, max_regions=1)
            contexts.extend(result['rowContexts'])
            pending.extend((f, result['nodes']) for f in result['frontier'])
        for values in itertools.product((0, 1), repeat=4):
            assignment = dict(zip('abcd', values))
            matches = [c for c in contexts if all(assignment[k] == v for k, v in c['fixed'].items())]
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]['guardValues'], [evaluate(g, assignment) == 'TRUE' for g in guards])

    def test_covering_array_raw_three_way_and_budget(self):
        domains = [B(n) for n in 'abcd']
        result = covering_array(domains, 3, 17)
        self.assertEqual(result['obligations'], 32)
        for names in itertools.combinations('abcd', 3):
            actual = {tuple(row[n] for n in names) for row in result['rows']}
            self.assertEqual(actual, set(itertools.product((0, 1), repeat=3)))
        self.assertEqual(result, covering_array(domains, 3, 17))
        with self.assertRaises(ValueError):
            covering_array(domains, 3, 17, max_obligations=2)

    def test_16_rows_unique(self):
        c, _ = run()
        self.assertEqual(len({tuple(r['assignments'].items()) for r in c['rows']}), 16)

    def test_fifo_10_defined_6_undefined_no_inverse(self):
        _, ev = run()
        st = [r['outputs'][0]['definitionState'] for r in ev]
        self.assertEqual((st.count('DEFINED'), st.count('UNDEFINED_CANDIDATE')), (10, 6))
        self.assertEqual(len([r for r in ev if r['outputs'][0]['value'] == 1]), 2)
        self.assertTrue(all(r['reachability'] == 'UNTESTED' for r in ev))
        self.assertEqual(coverage(16, 16, ev)['rowDefinitionRate'], 0.625)
        duplicated = ev[:-1] + [ev[0]]
        self.assertIsNone(coverage(16, 16, duplicated)['rowDefinitionRate'])

    def test_logic4_vs_unknown(self):
        self.assertEqual(domain_values(dict(id='x', type='logic4')), ['0', '1', 'X', 'Z'])
        self.assertEqual(evaluate({'var': 'x'}, {'x': 'X'}), UNKNOWN)
        for value in (2, -1, 'idle', None):
            self.assertEqual(evaluate({'var': 'x'}, {'x': value}), UNKNOWN)
        self.assertEqual(evaluate({'var': 'x'}, {'x': '0'}), FALSE)
        with self.assertRaises(ValueError):
            domain_values(dict(id='y', type='mystery'))

    def test_boundaries(self):
        self.assertEqual(numeric_boundary_values(8, False, [128]), [0, 127, 128, 129, 255])
        self.assertEqual(numeric_boundary_values(8, True), [-128, 127])
        self.assertEqual(occupancy_candidates(1), [0, 1])
        self.assertEqual(occupancy_candidates(8), [0, 1, 7, 8])

    def test_csr_three_way(self):
        d = [B('sw_clear'), B('hw_set'), B('reset')]
        self.assertEqual(exhaustive_chunk(d, 0, 100)['total'], 8)

    def test_multi_output_partial(self):
        reqs = REQS + [dict(id='P', guard={'var': 'wr_req'}, effects={'ptr': 1}, resource='p', time='t')]
        ev = evaluate_rows(exhaustive_chunk(FIFO, 0, 100)['rows'], reqs, ['write_accept', 'ptr'])
        self.assertTrue(any(r['rowState'] == 'PARTIALLY_DEFINED' for r in ev))

    def test_overlap_not_conflict(self):
        reqs = [dict(id='1', guard={'const': True}, effects={'o': 1}, resource='r', time='t1'),
                dict(id='2', guard={'const': True}, effects={'o': 0}, resource='r', time='t2')]
        self.assertEqual(classify_output(reqs, {}, 'o')['definitionState'], 'OVERLAP_CANDIDATE')
        reqs[1]['time'] = 't1'
        self.assertEqual(classify_output(reqs, {}, 'o')['definitionState'], 'CONFLICT_CANDIDATE')
        reqs[0]['priority'] = 0
        reqs[1]['priority'] = 5
        self.assertEqual(classify_output(reqs, {}, 'o')['definitionState'], 'DEFINED')

    def test_constraints_keep_rows(self):
        c, _ = run()
        cons = [dict(guard={'const': False}, evidenceRef='E')]
        self.assertTrue(constraints_eliminate_all(c['rows'], cons))
        ev = evaluate_rows(c['rows'], REQS, ['write_accept'], cons)
        self.assertEqual(len(ev), 16)
        self.assertEqual(ev[0]['excludedBy'], ['E'])

    def test_pairwise_vs_full(self):
        names = ['a', 'b', 'c', 'd']
        p = pairwise([B(n) for n in names])
        self.assertLess(len(p), 16)
        for i in range(4):
            for j in range(i + 1, 4):
                for x in (0, 1):
                    for y in (0, 1):
                        self.assertTrue(any(r[names[i]] == x and r[names[j]] == y for r in p))
        ev = evaluate_rows([dict(assignments=dict(r, full=0, rd_req=0, wr_req=0, reset=0)) for r in p],
                           REQS, ['write_accept'])
        self.assertIsNone(coverage(16, len(p), ev)['rowDefinitionRate'])

    def test_huge_count_and_limit_resume(self):
        d = [B('b%d' % i) for i in range(64)]
        self.assertEqual(total_count(d), 2 ** 64)
        c = exhaustive_chunk(d, 0, 5, limit=7)
        self.assertEqual(c['ungenerated'], 2 ** 64 - 5)
        c2 = exhaustive_chunk(d, c['cursor'], 5, limit=7)
        self.assertTrue(c2['limitReached'] and len(c2['rows']) == 2 and not c2['done'])
        self.assertEqual(row_at(d, 2 ** 64 - 1)['b0'], 1)
        ck = dict(expectedDigest=expected_set_digest(d), cursor=7)
        self.assertTrue(resume_check(d, ck))
        self.assertFalse(resume_check(d[:-1], ck))
        whole = [r['index'] for r in exhaustive_chunk(FIFO, 0, 100)['rows']]
        a = exhaustive_chunk(FIFO, 0, 6)
        b = exhaustive_chunk(FIFO, a['cursor'], 100)
        self.assertEqual([r['index'] for r in a['rows'] + b['rows']], whole)

    def test_stale(self):
        _, ev = run()
        dg = domain_digest(FIFO)
        self.assertIs(mark_stale(ev, dg, FIFO), ev)
        st = mark_stale(ev, dg, FIFO + [B('flush')])
        self.assertTrue(all(r['reviewState'] == 'STALE' for r in st))


if __name__ == '__main__':
    unittest.main()
