"""docs/74 §6.1 time model on small fixtures (TIME-D02, TIME-D03). Candidate contract."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import transaction_timeline as tt


def ev(**kw):
    base = dict(id='E1', transactionRef='T1', instanceRef='I1', domainRef='clkA', eventKind='request', origin='expected')
    return dict(base, **kw)


class Event(unittest.TestCase):
    def test_all_kinds_and_origins_accepted(self):
        for kind in tt.EVENT_KINDS:
            self.assertEqual(tt.check_event(ev(eventKind=kind)), [])
        for origin in tt.ORIGINS:
            self.assertEqual(tt.check_event(ev(origin=origin)), [])
        self.assertEqual(tt.check_event(ev(localEdge=0, phase='addr', artifactRef='A1',
                                           absoluteTime=dict(tick=10, unit='ps', base='sim0'))), [])

    def test_invalid_events(self):
        self.assertEqual(tt.check_event(ev(eventKind='grant')), ['event_kind_unknown'])
        self.assertEqual(tt.check_event(ev(origin='guessed')), ['origin_unknown'])
        self.assertEqual(tt.check_event(ev(localEdge=True)), ['local_edge_not_nonnegative_integer'])
        self.assertEqual(tt.check_event(ev(localEdge=-1)), ['local_edge_not_nonnegative_integer'])
        self.assertEqual(tt.check_event(ev(localEdge=1.5)), ['local_edge_not_nonnegative_integer'])
        self.assertEqual(tt.check_event(ev(extra=1)), ['field_unknown:extra'])
        self.assertEqual(tt.check_event(ev(phase='')), ['phase_empty'])
        self.assertEqual(tt.check_event('x'), ['event_not_object'])
        e = ev()
        del e['domainRef']
        self.assertEqual(tt.check_event(e), ['domainRef_missing'])

    def test_absolute_time_needs_integer_tick_unit_and_base(self):
        for bad, code in [(dict(tick=1.0, unit='ps', base='b'), 'absolute_time:tick_not_nonnegative_integer'),
                          (dict(tick=True, unit='ps', base='b'), 'absolute_time:tick_not_nonnegative_integer'),
                          (dict(tick=1, base='b'), 'absolute_time:unit_missing'),
                          (dict(tick=1, unit='ps'), 'absolute_time:base_missing')]:
            self.assertEqual(tt.check_event(ev(absoluteTime=bad)), [code])
        self.assertEqual(tt.check_event(ev(absoluteTime=5)), ['absolute_time:absolute_time_not_object'])


class VersionProfile(unittest.TestCase):
    """docs/74 §6.1 TimelineEvent has no version/profile field; none is invented, and they are not silently accepted."""

    def test_version_and_profile_fields_are_not_part_of_the_event(self):
        self.assertEqual(tt.check_event(ev(version='v2')), ['field_unknown:version'])
        self.assertEqual(tt.check_event(ev(profile='p1')), ['field_unknown:profile'])
        self.assertEqual(tt.compare_local_edge(ev(localEdge=1, profile='p1'), ev(localEdge=2))['order'], 'unknown')
        self.assertEqual(tt.compare_local_edge(ev(localEdge=1, profile='p1'), ev(localEdge=2))['basis'], 'invalid_event')

    def test_base_difference_stands_in_for_run_difference_without_ordering(self):
        a = ev(absoluteTime=dict(tick=1, unit='ps', base='run1'))
        b = ev(id='E2', absoluteTime=dict(tick=9, unit='ps', base='run2'))
        self.assertEqual(tt.compare_absolute_time(a, b), dict(order='unknown', basis='unit_or_base_differs'))


class Compare(unittest.TestCase):
    def test_same_domain_name_in_different_instances_is_not_a_shared_cycle(self):
        self.assertEqual(tt.compare_local_edge(ev(localEdge=1), ev(instanceRef='I2', localEdge=2)),
                         dict(order='unknown', basis='different_instance'))

    def test_d02_different_domain_edges_are_unknown(self):
        a, b = ev(localEdge=3), ev(id='E2', domainRef='clkB', localEdge=3)
        self.assertEqual(tt.compare_local_edge(a, b), dict(order='unknown', basis='different_domain'))
        self.assertEqual(tt.compare_local_edge(a, ev(id='E3', localEdge=5))['order'], 'before')
        self.assertEqual(tt.compare_local_edge(ev(id='E3', localEdge=5), a)['order'], 'after')
        self.assertEqual(tt.compare_local_edge(a, ev(id='E3', localEdge=3))['order'], 'same')

    def test_missing_edge_and_invalid_event_are_unknown(self):
        self.assertEqual(tt.compare_local_edge(ev(), ev(localEdge=1))['basis'], 'local_edge_missing')
        self.assertEqual(tt.compare_local_edge(ev(eventKind='x'), ev())['basis'], 'invalid_event')

    def test_absolute_time_needs_same_unit_and_base(self):
        def t(tick, unit='ps', base='sim0'):
            return ev(absoluteTime=dict(tick=tick, unit=unit, base=base))
        self.assertEqual(tt.compare_absolute_time(t(1), t(2))['order'], 'before')
        self.assertEqual(tt.compare_absolute_time(t(2), t(2))['order'], 'same')
        self.assertEqual(tt.compare_absolute_time(t(1), t(2, unit='ns'))['basis'], 'unit_or_base_differs')
        self.assertEqual(tt.compare_absolute_time(t(1), t(2, base='sim1'))['order'], 'unknown')
        self.assertEqual(tt.compare_absolute_time(t(1), ev())['basis'], 'absolute_time_missing')


class Interval(unittest.TestCase):
    EVENTS = [ev(id='S', localEdge=1), ev(id='F', eventKind='complete', localEdge=2), ev(id='X', transactionRef='T2')]

    def test_d03_open_end_is_distinct_from_missing_end(self):
        self.assertEqual(tt.make_interval(self.EVENTS, 'S'), dict(state='open_end', startRef='S', endRef=None))
        self.assertEqual(tt.make_interval(self.EVENTS, 'S', 'F'), dict(state='closed', startRef='S', endRef='F'))
        self.assertEqual(tt.make_interval(self.EVENTS, 'S', 'GONE')['basis'], 'missing_end_event')

    def test_invalid_intervals(self):
        self.assertEqual(tt.make_interval(self.EVENTS, 'NOPE')['basis'], 'missing_start_event')
        self.assertEqual(tt.make_interval(self.EVENTS, 'S', 'X')['basis'], 'different_transaction_or_instance')

    def test_interval_with_no_coordinates_is_not_ordered(self):
        self.assertEqual(tt.make_interval([ev(id='S'), ev(id='F', eventKind='complete')], 'S', 'F'),
                         dict(state='unknown', basis='local_edge_missing', startRef='S', endRef='F'))

    def test_interval_rejects_duplicate_mixed_origin_and_reversed_end(self):
        start = ev(id='S', localEdge=10)
        end = ev(id='F', localEdge=5)
        self.assertEqual(tt.make_interval([start, end], 'S', 'F')['basis'], 'end_before_start')
        self.assertEqual(tt.make_interval([start, dict(end, origin='observed')], 'S', 'F')['basis'], 'different_origin')
        self.assertEqual(tt.make_interval([start, start], 'S')['basis'], 'duplicate_event_id')
        self.assertEqual(tt.make_interval([dict(start, eventKind='bad')], 'S')['basis'], 'invalid_event')

    def test_interval_across_domains_requires_a_common_time_base(self):
        start = ev(id='S', localEdge=10)
        end = ev(id='F', domainRef='clkB', localEdge=5, eventKind='complete')
        self.assertEqual(tt.make_interval([start, end], 'S', 'F')['state'], 'unknown')
        start['absoluteTime'] = dict(tick=1, unit='ps', base='run')
        end['absoluteTime'] = dict(tick=2, unit='ps', base='run')
        self.assertEqual(tt.make_interval([start, end], 'S', 'F')['state'], 'closed')


if __name__ == '__main__':
    unittest.main()
