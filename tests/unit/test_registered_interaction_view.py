import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from sael.combination.interaction_view import project_case, registered_interactions
from sael.combination import interaction_preview

ROOT = Path(__file__).resolve().parents[2]


class RegisteredInteractionViewTest(unittest.TestCase):
    def model(self):
        cases = json.loads((ROOT / 'tests/contracts/combination-schema-cases.json').read_text('utf8'))['cases']
        groups = {kind: [c['record'] for c in cases if c['valid'] and c['record']['kind'] == kind]
                  for kind in ('OperationDefinition', 'InteractionCase')}
        return SimpleNamespace(by_kind=groups, profile='default', snapshot_id='S',
                               config={'projectId': 'P'}, records={}, resolved=set(), anchor_spans={})

    def test_registered_projection_preserves_types_and_phase(self):
        model = self.model()
        record = model.by_kind['InteractionCase'][0]
        projected = project_case(record)
        self.assertEqual(projected['expectations'][0]['typedExpectation'], record['expectations'][0]['expectation'])
        self.assertEqual(projected['steps'][0]['stimulusEvents'][0]['phase'], record['steps'][0]['stimuli'][0]['phase'])
        self.assertEqual(projected['expectations'][0]['value'], '0')
        self.assertNotEqual(projected['expectations'][0]['observable'], projected['expectations'][1]['observable'])

    def test_matrix_and_detail_use_registered_records_without_preview_file(self):
        model = self.model()
        compiled = registered_interactions(model)
        self.assertIs(registered_interactions(model), compiled)
        case_id = next(iter(compiled[1]))
        with patch.object(interaction_preview, 'related_links', return_value={}), \
             patch.object(interaction_preview, 'related_patterns', return_value={}), \
             patch.object(interaction_preview, 'related_execution_evidence', return_value={}):
            listing = interaction_preview.interaction_page(model)
            detail = interaction_preview.interaction_page(model, case_id=case_id)
            matrix = interaction_preview.interaction_page(model, matrix=(0, 0, 'same_edge'))
        self.assertEqual(listing['sourceKind'], 'canonical')
        self.assertEqual(detail['case']['id'], case_id)
        self.assertIn('stimulusEvents', detail['case']['steps'][0])
        self.assertTrue(matrix['cells'])
        self.assertFalse(detail['behaviorVerified'])


if __name__ == '__main__':
    unittest.main()
