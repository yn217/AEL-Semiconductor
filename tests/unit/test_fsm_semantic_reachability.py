import unittest

from sael.core.fsm_contract import semantic_reachability


class SemanticReachabilityTests(unittest.TestCase):
    def test_guard_priority_and_budget_do_not_claim_unreachable(self):
        fsm = dict(states=[dict(id=s) for s in ('idle', 'run', 'dead')],
                   resetRule=dict(initial='idle', anchors=['reset']), signals={'start': [0, 1]},
                   holdPolicy='implicit_hold', holdPolicyAnchors=['hold'], transitions=[
                       dict(id='go', **{'from': 'idle'}, to='run', guard={'start': 1}, sourceAnchors=['go']),
                       dict(id='never', **{'from': 'run'}, to='dead', guard={'start': 2}, sourceAnchors=['bad'])])
        partial = semantic_reachability(fsm, budget=1)
        self.assertEqual(partial['states'][2]['status'], 'unknown')
        result = semantic_reachability(fsm)
        self.assertEqual(result['states'][1]['status'], 'reachable')
        self.assertEqual(result['states'][1]['witness'][0]['transition'], 'go')
        self.assertEqual(result['states'][2]['status'], 'unknown')  # Invalid guard domain.
        fsm['transitions'][1]['guard'] = {'start': 0}
        self.assertEqual(semantic_reachability(fsm)['states'][2]['status'], 'reachable')
        fsm['transitions'].pop()
        self.assertEqual(semantic_reachability(fsm)['states'][2]['status'], 'unreachable')
