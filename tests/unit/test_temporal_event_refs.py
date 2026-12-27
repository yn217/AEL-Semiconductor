import unittest

from sael.analysis.transaction_timeline import compare_event_refs, read_view


def event(domain='clk', edge=3, phase='sampled', tick=None):
    ref = dict(domainRef=domain, localEdge=edge, phase=phase)
    if tick is not None:
        ref['absoluteTick'] = tick
    return ref


class TemporalEventRefsTest(unittest.TestCase):
    def test_phase_and_next_edge(self):
        self.assertEqual(compare_event_refs(event(phase='pre_sample'), event())['order'], 'before')
        self.assertEqual(compare_event_refs(event(phase='post_update'), event(edge=4, phase='pre_sample'))['order'], 'before')
        self.assertEqual(compare_event_refs(event(), event(domain='other'))['order'], 'unknown')

    def test_absolute_ticks_and_simultaneous_domains(self):
        context = dict(unit='ns', base='run')
        a = event(tick='9' * 5000)
        b = event(domain='other', tick='1' + '0' * 5000)
        self.assertEqual(compare_event_refs(a, b, basis='absolute_ticks', tick_context=context)['order'], 'before')
        b['absoluteTick'] = a['absoluteTick']
        self.assertEqual(compare_event_refs(a, b, basis='absolute_ticks', tick_context=context)['order'], 'same_tick')
        self.assertEqual(compare_event_refs(a, b, basis='absolute_ticks')['order'], 'unknown')

    def test_invalid_and_missing_coordinates(self):
        for tick in ('01', '-1', 3, '1.0'):
            self.assertEqual(compare_event_refs(event(tick=tick), event())['order'], 'unknown')
        self.assertEqual(compare_event_refs(event(phase='delta'), event())['order'], 'unknown')
        self.assertEqual(compare_event_refs(event(), event(), basis='absolute_ticks',
                                            tick_context=dict(unit='ns', base='run'))['order'], 'unknown')

    def test_view_orders_phases_at_same_edge(self):
        base = dict(kind='TimelineEvent', snapshot='s', profile='p', transactionRef='t',
                    instanceRef='i', domainRef='clk', localEdge=3, eventKind='request', origin='expected')
        records = [dict(base, id='a', phase='post_update'), dict(base, id='b', phase='pre_sample'),
                   dict(base, id='c', phase='sampled')]
        view = read_view('s', 'p', records, 'cycle', 3, 3)
        self.assertEqual([e['id'] for e in view['events']], ['b', 'c', 'a'])
