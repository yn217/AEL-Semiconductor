import unittest

from power_exploration import enumerate_candidates


class PowerDownTransitionTests(unittest.TestCase):
    def test_off_self_transition_is_not_a_power_down(self):
        contract = dict(snapshot='S', profile='P', states=[dict(id='ON', kind='on'), dict(id='OFF', kind='off')],
                        transitions=[dict(id='down', **{'from': 'ON', 'to': 'OFF'}),
                                     dict(id='hold', **{'from': 'OFF', 'to': 'OFF'})],
                        domains=[dict(id='D', stateRefs=['ON', 'OFF'], transitionRefs=['down', 'hold'],
                                      operations=dict(requests=['req']))])
        pairs = [c for c in enumerate_candidates(contract) if c['category'] == 'request_x_power_down']
        self.assertEqual([p['refs'] for p in pairs], [['req', 'down']])
        contract['transitions'][0]['from'] = 'OFF'
        pairs = [c for c in enumerate_candidates(contract) if c['category'] == 'request_x_power_down']
        self.assertEqual(pairs[0]['status'], 'unknown')

    def test_unknown_source_kind_does_not_establish_power_down(self):
        contract = dict(snapshot='S', profile='P', states=[dict(id='A'), dict(id='B', kind='off')],
                        transitions=[dict(id='T', **{'from': 'A', 'to': 'B'})],
                        domains=[dict(id='D', stateRefs=['A', 'B'], transitionRefs=['T'], operations=dict(requests=['r']))])
        pairs = [c for c in enumerate_candidates(contract) if c['category'] == 'request_x_power_down']
        self.assertEqual(pairs[0]['status'], 'unknown')
        self.assertIn('unresolved:power_down_transition:T', pairs[0]['missing'])
