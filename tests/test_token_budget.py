import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from token_budget import SizePolicy, build_manifest, estimate_tokens, split_units

PROFILE = {'profileId': 'MODEL-A', 'revision': 1, 'contextLimit': 32768, 'inputLimit': None,
           'outputLimit': 8192, 'reasoningAccounting': 'IN_OUTPUT', 'status': 'UNVERIFIED'}
EST = {'system': 1000, 'instruction': 1000, 'context': 3000, 'schema': 1000, 'tool': 1000,
       'primary': 5000, 'output': 6000, 'reasoning': None, 'safety': 3000}


def man(profile=PROFILE, quality=2000, **over):
    return build_manifest(profile, 'T', 'DENSE_TABLE', dict(EST, **over), quality)


class Budget(unittest.TestCase):
    def test_capacity_residual_and_quality_cap(self):
        m = man(quality=100000)
        self.assertEqual(m['primaryLimit'], 16768)
        self.assertEqual(man()['primaryLimit'], 2000)
        self.assertIn('PROFILE_UNVERIFIED', m['diagnostics'])

    def test_reasoning_not_double_counted(self):
        self.assertEqual(man(reasoning=5000, quality=100000)['primaryLimit'], 16768)
        sep = dict(PROFILE, reasoningAccounting='SEPARATE')
        self.assertEqual(man(sep, 100000, reasoning=5000)['primaryLimit'], 11768)

    def test_unknown_never_zero(self):
        m = man(tool=None)
        self.assertEqual((m['status'], m['primaryLimit']), ('UNKNOWN', None))
        self.assertIn('UNKNOWN_TOOL', m['diagnostics'])
        sep = dict(PROFILE, reasoningAccounting='SEPARATE')
        self.assertIn('UNKNOWN_REASONING', man(sep)['diagnostics'])

    def test_input_limit_and_output_reserve(self):
        m = man(dict(PROFILE, inputLimit=8000), 100000)
        self.assertEqual(m['primaryLimit'], 1000)
        m = man(output=9000)
        self.assertEqual(m['status'], 'BLOCKED')
        self.assertIn('OUTPUT_RESERVE_EXCEEDS_LIMIT', m['diagnostics'])

    def test_negative_residual_blocked(self):
        m = man(context=30000)
        self.assertEqual((m['status'], m['primaryLimit']), ('BLOCKED', 0))

    def test_resplit_flag(self):
        self.assertIn('RESPLIT_REQUIRED', man()['diagnostics'])


class Estimate(unittest.TestCase):
    def test_kinds_differ_and_bounds(self):
        text = 'abcdefghij' * 10
        a = estimate_tokens(text, 'ENGLISH')
        b = estimate_tokens(text, 'SYSTEMVERILOG')
        self.assertNotEqual(a['method'], b['method'])
        self.assertGreater(estimate_tokens('あ' * 100, 'JAPANESE')['tokens'], a['tokens'])
        self.assertIsNone(estimate_tokens('', 'IMAGE')['tokens'])
        self.assertGreater(a['errorBound'], 0)


class Split(unittest.TestCase):
    def test_obligations_preserved_and_oversize_blocked(self):
        units = [('a', 900, {1}), ('b', 900, {2}), ('c', 5000, {3}), ('d', 100, {4})]
        r = split_units(units, 2000)
        self.assertEqual(r['tasks'], [['a', 'b', 'd']])
        self.assertEqual(r['blocked'], ['c'])
        self.assertEqual(split_units(units[:2], 1000)['tasks'], [['a'], ['b']])


class Policy(unittest.TestCase):
    def runs(self, n, **kw):
        return [dict({'fingerprint': 'f1', 'qualityOk': True}, **kw) for _ in range(n)]

    def test_shrink_on_truncation(self):
        p = SizePolicy()
        pr = p.propose(self.runs(1, truncated=True), 'f1')
        self.assertEqual((pr['action'], pr['limit']), ('SHRINK', 1000))

    def test_no_growth_without_approval_or_samples(self):
        p = SizePolicy()
        self.assertEqual(p.propose(self.runs(1), 'f1', True)['action'], 'KEEP')
        self.assertEqual(p.propose(self.runs(5), 'f1', False)['action'], 'KEEP')
        self.assertEqual(p.propose(self.runs(5), 'f1', True)['action'], 'GROW')

    def test_stale_fingerprint_ignored(self):
        self.assertEqual(SizePolicy().propose(self.runs(5), 'f2', True)['action'], 'KEEP')
        self.assertEqual(SizePolicy().propose(self.runs(5, truncated=True), 'f2')['action'], 'KEEP')

    def test_history_and_rollback(self):
        p = SizePolicy()
        pr = p.propose(self.runs(1, missingObligations=['O1']), 'f1')
        self.assertFalse(p.apply(pr, False))
        self.assertTrue(p.apply(pr, True))
        self.assertEqual(p.limit, 1000)
        p.rollback()
        self.assertEqual((p.limit, p.revision, len(p.history)), (2000, 3, 3))


if __name__ == '__main__':
    unittest.main()
