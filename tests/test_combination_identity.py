import json
import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from combination_identity import canonical, decision_canonical, interaction_canonical, identity_key


class CombinationIdentityTests(unittest.TestCase):
    def test_duplicate_referenced_ids_do_not_produce_a_key(self):
        cases = json.loads((ROOT / 'tests/contracts/combination-identity-vectors.json').read_text('utf8'))['cases']
        case = next(c for c in cases if c['id'] == 'VEC-IC-01')
        for field in ('steps', 'operations', 'resources'):
            record, operations, resources = (copy.deepcopy(case[k]) for k in ('record', 'operations', 'resources'))
            rows = record['steps'] if field == 'steps' else operations if field == 'operations' else resources
            rows.append(copy.deepcopy(rows[0]))
            with self.subTest(field=field):
                self.assertIsNone(interaction_canonical(record, operations, resources))

    def test_fixed_contract_vectors(self):
        cases = json.loads((ROOT / "tests/contracts/combination-identity-vectors.json").read_text("utf8"))["cases"]
        base = next(c["expectedCanonical"] for c in cases if c["id"] == "VEC-IC-01")
        for case in cases:
            with self.subTest(case=case["id"]):
                interaction = case["kind"] == "interaction"
                actual = (interaction_canonical(case["record"], case["operations"], case["resources"])
                          if interaction else decision_canonical(case["tableId"], case["profileId"],
                                                                case["selections"], case["axisIds"]))
                if "expectedCanonical" in case:
                    self.assertEqual(actual, case["expectedCanonical"])
                else:
                    self.assertIsNotNone(actual)
                    self.assertNotEqual(actual, base)
                if "expectedKey" in case:
                    self.assertEqual(identity_key(actual, interaction=interaction), case["expectedKey"])

    def test_invalid_canonical_values(self):
        for value in ("\ud800", -1, 2**53, 1.5, {"x": 1}):
            with self.subTest(value=repr(value)), self.assertRaises((ValueError, UnicodeError)):
                canonical(value)
        self.assertIsNone(identity_key(None, interaction=True))
