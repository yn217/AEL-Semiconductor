from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fsm_contract import build_sync_model, select, evidence_status

FSM = dict(transitions=[dict(id='T1', event='start', to='RUN', **{'from': 'IDLE'}),
                        dict(id='T2', event='stop', to='IDLE', **{'from': 'RUN'})])
LINKS = [dict(id='L1', view='table', transitionId='T1', anchors=['A1']),
         dict(id='L2', view='diagram', transitionId='T1'),
         dict(id='L3', view='rtl_case', transitionId='T1', anchors=['R1']),
         dict(id='L4', view='sva', transitionId='T1', anchors=['S1'])]


class FsmContractTests(unittest.TestCase):
    def model(self, fsm=FSM, links=LINKS, snap='s1', profile='p1'):
        return build_sync_model(fsm, links, snap, profile)

    def test_selection_reaches_every_view_and_reverse(self):
        m = self.model()
        sel = select(m, 'T1', view='table')
        self.assertEqual(sel['cell'], ['IDLE', 'start'])
        self.assertEqual(sel['targets']['rtl_case'][0]['anchors'], ['R1'])
        self.assertEqual(select(m, link_id='L4')['transitionId'], 'T1')

    def test_missing_views_are_unknown_not_guessed(self):
        sel = select(self.model(), 'T2')
        self.assertTrue(all(t['status'] == 'unknown' for t in sel['targets'].values()))
        self.assertEqual(self.model()['transitions']['T1']['missing'], ['rtl_if'])

    def test_layout_changes_keep_meaning(self):
        a = self.model()
        b = self.model(dict(transitions=list(reversed(FSM['transitions'])), x=5, order=[2, 1]), list(reversed(LINKS)))
        self.assertEqual(a['semanticDigest'], b['semanticDigest'])
        c = self.model(dict(transitions=[dict(FSM['transitions'][0], to='IDLE'), FSM['transitions'][1]]))
        self.assertNotEqual(a['semanticDigest'], c['semanticDigest'])

    def test_snapshot_or_profile_change_makes_evidence_stale(self):
        m = self.model()
        self.assertEqual(evidence_status(m, dict(snapshot='s1', profile='p1')), 'current')
        self.assertEqual(evidence_status(m, dict(snapshot='s0', profile='p1')), 'stale')
        self.assertEqual(evidence_status(m, dict(snapshot='s1', profile='p2')), 'stale')
        self.assertEqual(evidence_status(m, {}), 'unknown')
        self.assertNotEqual(self.model(snap='s2')['semanticDigest'], m['semanticDigest'])

    def test_invalid_input_rejected(self):
        bad = [dict(links=[dict(id='X', view='table', transitionId='NOPE')]),
               dict(links=[dict(id='X', view='bogus', transitionId='T1')]),
               dict(links=[LINKS[0], LINKS[0]]),
               dict(fsm=dict(transitions=[FSM['transitions'][0]] * 2)),
               dict(snap=''), dict(profile='')]
        for kw in bad:
            with self.assertRaises(ValueError, msg=kw):
                self.model(**kw)
        with self.assertRaises(ValueError):
            select(self.model(), 'NOPE')
        with self.assertRaises(ValueError):
            select(self.model(), link_id='NOPE')


if __name__ == '__main__':
    unittest.main()
