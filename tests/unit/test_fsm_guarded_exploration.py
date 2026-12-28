import unittest

from fsm_contract_exploration import explore_fsm


class GuardedExplorationTests(unittest.TestCase):
    def test_unique_guarded_transition_is_not_assumed_to_fire(self):
        fsm = dict(states=[dict(id='IDLE'), dict(id='RUN')], events=['start'],
                   transitions=[dict(id='T', event='start', to='RUN', guard={'enable': 1},
                                     outputs='busy=1', resources='allocated', sourceAnchors=['A1'],
                                     **{'from': 'IDLE'})])
        result = explore_fsm(fsm)
        target = next(t for t in result['targets'] if t['kind'] == 'state_event'
                      and t['scope'] == dict(state='IDLE', event='start'))
        self.assertTrue(all(v['expected'] == 'unknown' for v in target['aspects'].values()))
        fsm['transitions'][0]['guard'] = {}
        result = explore_fsm(fsm)
        target = next(t for t in result['targets'] if t['kind'] == 'state_event'
                      and t['scope'] == dict(state='IDLE', event='start'))
        self.assertEqual(target['aspects']['state']['expected'], 'RUN')
        self.assertEqual(target['aspects']['resource']['expected'], 'allocated')
