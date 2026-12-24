import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader as loader


class TraceSchemaDispatchTests(unittest.TestCase):
    def test_non_ai_path_matches_full_schema(self):
        path = next((ROOT / 'examples/sync_fifo/.sael/traces').glob('*.json'))
        original = json.loads(path.read_text(encoding='utf8'))
        base = loader.validators()['Trace']
        specialized = loader.non_ai_trace_validator()
        self.assertIsNotNone(specialized)
        cases = []
        for origin in ('manual', 'imported'):
            for change in ({}, {'id': 'bad'}, {'scope': []}, {'from': {}},
                           {'anchors': 'bad'}, {'extra': True}, {'proposalMetadata': {'x': 1}}):
                cases.append(dict(copy.deepcopy(original), origin=origin, **change))
        for case in cases:
            with self.subTest(case=case):
                self.assertEqual(specialized.is_valid(case), base.is_valid(case))
        ai = dict(original, origin='ai')
        ai.pop('proposalMetadata', None)
        self.assertFalse(base.is_valid(ai))
        with self.assertRaises(ValueError):
            loader.validate(ai)
        missing = dict(original)
        missing.pop('origin')
        with self.assertRaises(ValueError):
            loader.validate(missing)


if __name__ == '__main__':
    unittest.main()
