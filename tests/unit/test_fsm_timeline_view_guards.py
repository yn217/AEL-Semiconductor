import unittest

import transaction_timeline as timeline


class TimelineWindowGuards(unittest.TestCase):
    def event(self, id, tick, kind='stall'):
        return dict(kind='TimelineEvent', snapshot='S', profile='P', id=id, transactionRef='T',
                    instanceRef='I', domainRef='clk', origin='observed', eventKind=kind,
                    absoluteTime=dict(tick=tick, unit='ps', base='run'))

    def test_window_keeps_boundary_context_without_returning_all_events(self):
        events = [self.event('a', 0, 'accept'), *[self.event(str(i), i) for i in range(1, 100)],
                  self.event('z', 100, 'complete')]
        view = timeline.read_view('S', 'P', events, 'time', 40, 42)
        ids = [e['id'] for e in view['events']]
        self.assertIn('a', ids)
        self.assertTrue({'40', '41', '42'} <= set(ids))
        self.assertLessEqual(len(ids), 6)

    def test_duplicate_id_never_becomes_a_single_observation(self):
        events = [self.event('same', 1), self.event('same', 2)]
        view = timeline.read_view('S', 'P', events, 'time', 0, 3)
        self.assertEqual(view['events'], [])
        self.assertTrue(all('duplicate_event_id' in e['reasons'] for e in view['excluded']))
