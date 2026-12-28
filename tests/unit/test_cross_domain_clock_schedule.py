import unittest

from sael.combination.behavior_exploration import make_event, check_relation


def event(domain, cycle):
    return make_event(domain + str(cycle), 'accept', 'fifo', domain, cycle)


def schedule():
    return dict(state='approved', reviewRef='review-clock-1',
                tickByDomain={'write': {'0': 0, '1': 4, '2': 8},
                              'read': {'0': 0, '1': 6, '2': 12}})


class ClockScheduleTests(unittest.TestCase):
    def test_common_tick_orders_events_without_claiming_same_edge(self):
        a, b = event('write', 1), event('read', 1)
        self.assertEqual(check_relation(a, b, 'before', timebase=schedule())['gapTicks'], 2)
        self.assertEqual(check_relation(a, b, 'before', timebase=schedule(),
                                        min_gap=2, max_gap=2, gap_unit='tick')['status'], 'satisfied')
        self.assertEqual(check_relation(b, a, 'after', timebase=schedule())['status'], 'satisfied')
        self.assertEqual(check_relation(event('write', 0), event('read', 0), 'same_edge',
                                        timebase=schedule())['status'], 'violated')
        self.assertEqual(check_relation(a, b, 'before', timebase=schedule(), min_gap=1)['reason'],
                         'cross-domain-gap-unit-required')

    def test_no_unapproved_or_extrapolated_schedule(self):
        a, b = event('write', 1), event('read', 3)
        proposed = schedule()
        proposed['state'] = 'proposed'
        self.assertEqual(check_relation(a, b, 'before', timebase=proposed)['status'], 'unknown')
        self.assertEqual(check_relation(a, b, 'before', timebase=schedule())['reason'],
                         'clock-schedule-edge-missing')
        invalid = schedule()
        invalid['tickByDomain']['read']['2'] = 5
        self.assertEqual(check_relation(a, event('read', 1), 'before', timebase=invalid)['reason'],
                         'invalid-clock-schedule')


if __name__ == '__main__':
    unittest.main()
