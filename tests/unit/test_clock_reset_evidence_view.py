import unittest

from sael.core.clock_reset_view import read_view
from test_clock_reset_domain_model import GOOD


class ClockResetEvidenceViewTests(unittest.TestCase):
    def test_reset_intent_and_unresolved_clocks_are_visible_without_inference(self):
        reset = dict(GOOD['ResetDomain'], targetClockRefs=['clk_a', 'missing'])
        view = read_view(reset['snapshotId'], reset['profileId'], [GOOD['ClockDomain'], reset])
        self.assertEqual(len(view['resets']), 1)
        r = view['resets'][0]
        self.assertEqual(r['targetClockRefs'], ['clk_a', 'missing'])
        self.assertEqual(r['unresolvedClockRefs'], ['missing'])
        self.assertEqual(r['releaseCondition'], 'unknown')
        self.assertEqual(r['anchors'], ['A-2'])

    def test_reverse_crossing_has_mode_specific_relation_evidence(self):
        relation = GOOD['ClockRelation']
        crossing = dict(GOOD['CrossingIntent'], sourceEndpoint={'clockRef': relation['b']},
                        destinationEndpoint={'clockRef': relation['a']})
        view = read_view(relation['snapshotId'], relation['profileId'], [relation, crossing])
        cell = next(c for c in view['cells'] if c['source'] == relation['b'])
        self.assertEqual(cell['modeRelations'][relation['mode']], relation['relation'])
        self.assertEqual(cell['relationEvidence'][0]['id'], relation['id'])
        self.assertEqual(cell['relationEvidence'][0]['anchors'],
                         [a['anchorId'] for a in relation['sourceAnchors']])

    def test_rejected_reset_and_relation_do_not_establish_intent(self):
        reset = dict(GOOD['ResetDomain'], reviewState='rejected')
        relation = dict(GOOD['ClockRelation'], reviewState='rejected')
        crossing = dict(GOOD['CrossingIntent'], sourceEndpoint={'clockRef': 'clk_a'},
                        destinationEndpoint={'clockRef': 'clk_b'})
        view = read_view(reset['snapshotId'], reset['profileId'], [reset, relation, crossing])
        self.assertEqual(view['resets'], [])
        self.assertEqual(view['crossings'][0]['relation'], 'unknown')
        self.assertEqual(sum(f['code'] == 'review-rejected' for f in view['findings']), 2)


if __name__ == '__main__':
    unittest.main()
