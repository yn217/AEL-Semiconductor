import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from check_semantic_fixture import validate


class SemanticFixtureTest(unittest.TestCase):
    def test_pinned_fixture_and_bad_quote(self):
        fixture = json.loads((ROOT / 'tests/contracts/sync-fifo-semantic-trace-vectors.json').read_text(encoding='utf-8'))
        result = validate(ROOT, fixture)
        self.assertEqual((result['cases'], result['spans']), (9, 50))
        damaged = copy.deepcopy(fixture)
        damaged['cases'][0]['source']['quote'] += '!'
        with self.assertRaisesRegex(ValueError, 'Invalid quote'):
            validate(ROOT, damaged)
