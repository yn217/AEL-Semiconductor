import unittest

from sael.core.clock_reset_domain import compare_pulse_timing


class PulseTimingComparisonTests(unittest.TestCase):
    def test_boundaries_and_units(self):
        timing = dict(unit='ns', observedUnit='ns', sourceAnchors=['A'], minimumWidth=5,
                      observedWidth=5, minimumInterval=10, observedInterval=9)
        crossing = dict(transferKind='pulse', pulseTiming=timing)
        result = compare_pulse_timing(crossing)
        self.assertEqual(result['checks'], dict(width='meets_constraint', interval='violates_constraint'))
        self.assertEqual((result['status'], result['safety']), ('violation', 'not_proven'))
        timing['observedUnit'] = 'cycles'
        self.assertEqual(compare_pulse_timing(crossing)['status'], 'unknown')
