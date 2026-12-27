import unittest

import clock_reset_exploration as exploration


class PulseBoundaryTests(unittest.TestCase):
    def test_only_stated_limits_produce_concrete_values(self):
        limits = {'pulse_width': dict(minimum=10, step=2, unit='ns', sourceAnchors=['A'])}
        result = exploration.explore('P', 'v1', pulse_limits=limits)
        rows = [r for r in result['candidates'] if r['category'] == 'pulse_width_interval']
        self.assertEqual(len(rows), 9)
        self.assertEqual({r['operands']['pulse_widthValue'] for r in rows}, {8, 10, 12})
        self.assertTrue(all('pulse_intervalValue' not in r['operands'] for r in rows))
        self.assertTrue(all(r['explorationState'] == 'unexplored' for r in rows))

    def test_unanchored_or_invalid_limits_are_rejected(self):
        for limit in (dict(minimum=10, step=1, unit='ns', sourceAnchors=[]),
                      dict(minimum=0, step=1, unit='ns', sourceAnchors=['A'])):
            with self.assertRaises(ValueError):
                exploration.explore('P', 'v1', pulse_limits={'pulse_width': limit})
        with self.assertRaises(ValueError):
            exploration.explore('P', 'v1', modes=['normal', 'normal'])
