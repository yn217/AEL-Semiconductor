import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from interaction_preview import _spec_anchors


class InteractionGapBasisTests(unittest.TestCase):
    def test_rtl_anchor_cannot_clear_canonical_specification_gap(self):
        model = SimpleNamespace(records={
            'S': dict(kind='Anchor', artifact='spec'), 'R': dict(kind='Anchor', artifact='rtl'),
            'spec': dict(artifactKind='spec'), 'rtl': dict(artifactKind='rtl')},
            resolved={'S', 'R'}, anchor_spans={'S': (1, 2), 'R': (1, 2)})
        case = dict(kind='InteractionCase', expectations=[dict(sourceAnchorRefs=['S', 'R'])])
        self.assertEqual(_spec_anchors(model, case), {'S': True})
        self.assertEqual(_spec_anchors(model, dict(case, kind='legacy')), {'S': True, 'R': True})


if __name__ == '__main__':
    unittest.main()
