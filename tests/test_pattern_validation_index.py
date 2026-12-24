from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader


class PatternValidationIndexTest(unittest.TestCase):
    def test_large_pattern_indexes_fields_once(self):
        pattern = dict(id='VP-LARGE', requirements=['REQ-1'], profiles=['default'],
                       stimulus=[dict(id='ST-1')], expected=[dict(id=f'CP-{i}',
                       stimulusRef='ST-1', obligationRefs=['OB-1']) for i in range(10000)])
        diagnostics = []
        model = SimpleNamespace(ref=lambda rid, oid, kind: dict(requirementId='REQ-1', profileId='default'),
                                report=lambda *args: diagnostics.append(args))
        with patch.object(model_loader, 'fields', wraps=model_loader.fields) as fields:
            model_loader.Model.check_pattern(model, pattern)
            self.assertEqual(fields.call_count, 1)
        self.assertEqual(diagnostics, [])
        pattern['expected'][-1]['stimulusRef'] = 'UNKNOWN'
        model_loader.Model.check_pattern(model, pattern)
        self.assertEqual(diagnostics[0][0], 'VP-001')


if __name__ == '__main__':
    unittest.main()
