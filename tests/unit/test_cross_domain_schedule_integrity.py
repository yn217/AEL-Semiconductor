import unittest

from sequence_exploration import compare_cycles


class CrossDomainScheduleIntegrityTests(unittest.TestCase):
    def test_conflicting_schedules_do_not_depend_on_input_order(self):
        a = dict(clockDomain='write', cycle=2)
        b = dict(clockDomain='read', cycle=1)
        first = dict(unit='ns', evidenceRefs=['spec-a'], domains={
            'write': dict(period=2, offset=0), 'read': dict(period=2, offset=0)})
        second = dict(unit='ns', evidenceRefs=['spec-b'], domains={
            'write': dict(period=2, offset=0), 'read': dict(period=2, offset=5)})
        self.assertEqual(compare_cycles(a, b, [first]), 'after')
        self.assertEqual(compare_cycles(a, b, [second]), 'before')
        self.assertEqual(compare_cycles(a, b, [first, second]), 'unknown')
        self.assertEqual(compare_cycles(a, b, [second, first]), 'unknown')

    def test_malformed_evidence_and_schedule_do_not_establish_order(self):
        a, b = dict(clockDomain='a', cycle=0), dict(clockDomain='b', cycle=1)
        schedule = dict(unit='ns', evidenceRefs='not-a-list', domains={
            'a': dict(period=1, offset=0), 'b': dict(period=1, offset=0)})
        self.assertEqual(compare_cycles(a, b, [schedule]), 'unknown')
        schedule['evidenceRefs'] = ['spec']
        schedule['domains']['b']['period'] = 0
        self.assertEqual(compare_cycles(a, b, [schedule]), 'unknown')

    def test_exact_fractional_periods_and_offsets(self):
        schedule = dict(unit='ns', evidenceRefs=['spec'], domains={
            'a': dict(period='0.1', offset='0.2'), 'b': dict(period='0.3', offset=0)})
        self.assertEqual(compare_cycles(dict(clockDomain='a', cycle=1),
                                        dict(clockDomain='b', cycle=1), [schedule]), 'same')


if __name__ == '__main__':
    unittest.main()
