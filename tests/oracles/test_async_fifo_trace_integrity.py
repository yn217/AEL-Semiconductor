"""Independent boundary cases for trace integrity and cross-domain reset release."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'reference'))
import async_fifo_oracle as fifo


def reset(t, level):
    return dict(d='x', t=t, level=level)


def write(t, **changes):
    return dict(dict(d='w', t=t, en=1, data=41, ready=1, full=0, accept=1, gray=0, peerReady=1), **changes)


def read(t, **changes):
    return dict(dict(d='r', t=t, en=1, ready=1, empty=0, accept=1, valid=0, rdata=0, gray=0, peerReady=1), **changes)


class TraceIntegrityTests(unittest.TestCase):
    def test_empty_unordered_and_duplicate_edges_never_pass(self):
        for trace in ([], [reset(0, 0), reset(1, 1), write(5), write(4)],
                      [reset(0, 0), reset(1, 1), write(5), write(5)], [dict(d='r', t=0)]):
            with self.subTest(trace=trace):
                self.assertEqual(fifo.evaluate(trace).verdict(), 'unknown')

    def test_one_sided_trace_is_unknown(self):
        writes_only = [reset(0, 0), reset(1, 1), write(5)]
        reads_only = [reset(0, 0), reset(1, 1), read(5, empty=1, accept=0)]
        for trace in (writes_only, reads_only):
            with self.subTest(trace=trace):
                self.assertEqual(fifo.evaluate(trace).verdict(), 'unknown')

    def test_checkpoint_results_carry_contract_fields(self):
        trace = [reset(0, 0), reset(1, 1), write(5), write(8, accept=0, gray=1)]
        result = fifo.evaluate(trace, case_id='case-1', source_digest='abc')
        self.assertEqual([r['status'] for r in result.results], ['pass', 'pass', 'pass', 'fail'])
        failed = result.results[3]
        self.assertEqual(set(failed), {'fixtureId', 'sourceDigest', 'profileId', 'oracleVersion', 'caseId',
                                       'checkpointId', 'initialState', 'assumptions', 'requirementRefs',
                                       'expected', 'actual', 'status', 'environmentViolation', 'reason', 'eventRef'})
        self.assertEqual((failed['caseId'], failed['sourceDigest'], failed['checkpointId']), ('case-1', 'abc', 't=8'))
        self.assertEqual(failed['initialState'], 'reset_prefix')
        self.assertEqual(failed['requirementRefs'], ['REQ-AF-001'])
        self.assertEqual(failed['eventRef'], {'index': 3, 'domain': None})
        finding = result.findings[0]
        self.assertEqual((finding['expected'], finding['actual']), (1, 0))
        self.assertEqual(finding['eventRef'], {'index': 3, 'domain': 'w'})
        self.assertEqual(result.verdict(), 'fail')

    def test_traffic_before_peer_release_is_environment_violation(self):
        for event in (write(5, peerReady=0), read(5, peerReady=0, empty=1, accept=0)):
            result = fifo.evaluate([reset(0, 0), reset(1, 1), event])
            self.assertEqual(result.verdict(), 'unknown')
            self.assertTrue(any(f['environmentViolation'] for f in result.findings))
            self.assertFalse(any(f['status'] == 'pass' for f in result.findings))

    def test_simultaneous_read_write_uses_pre_queue_in_either_order(self):
        prefix = [reset(0, 0), reset(1, 1), write(5)]
        simultaneous = [write(8, data=42, gray=1), read(8)]
        suffix = [read(10, en=0, accept=0, valid=1, rdata=41, gray=1)]
        for group in (simultaneous, simultaneous[::-1]):
            result = fifo.evaluate(prefix + group + suffix)
            self.assertEqual(result.verdict(), 'pass', result.findings)
            self.assertEqual(list(result.queue), [42])
