import unittest

from interrupt_exploration import SLOTS, event_interaction_vectors


class InterruptInteractionVectorTests(unittest.TestCase):
    def test_mask_release_and_clear_set_are_distinct_candidates(self):
        source = dict(id='A', profileId='P', snapshotId='S', triggerKind='level')
        rows = event_interaction_vectors(source, profile='P', snapshot='S')
        self.assertEqual(len({r['id'] for r in rows}), 64)
        self.assertTrue(any(r['stimulus'] == dict(event=True, maskBefore=True, masked=False, clear=True,
                                                  reset=False, pendingBefore=True) for r in rows))
        for row in rows:
            self.assertFalse(row['behaviorVerified'])
            self.assertEqual(set(row['expectations']), set(SLOTS))
            self.assertTrue(all(v['state'] == 'unknown' for v in row['expectations'].values()))

    def test_source_from_other_snapshot_is_rejected(self):
        with self.assertRaises(ValueError):
            event_interaction_vectors(dict(id='A', profileId='P', snapshotId='old'), profile='P', snapshot='S')
