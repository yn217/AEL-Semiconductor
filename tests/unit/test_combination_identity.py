import json
import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from combination_identity import canonical, decision_canonical, interaction_canonical, identity_key


class CombinationIdentityTests(unittest.TestCase):
    def test_index_preserves_semantic_key_for_referenced_catalog(self):
        from combination_index import populate
        vectors = json.loads((ROOT / 'tests/contracts/combination-identity-vectors.json').read_text('utf8'))['cases']
        case = next(c for c in vectors if c['id'] == 'VEC-IC-01')
        class IndexDb:
            def __init__(self): self.key = None
            def execute(self, sql, args=()):
                if "kind='InteractionCase'" in sql and 'SELECT entity_id,json' in sql:
                    return [('C1', json.dumps(case['record']))]
                if 'SELECT entity_id,json' in sql:
                    kind = args[1] if len(args) > 1 else None
                    rows = case['operations'] if kind == 'OperationDefinition' else case['resources']
                    return [(r['id'], json.dumps(r)) for r in rows]
                if 'INSERT INTO comb_interaction' in sql:
                    self.key = args[2]
                return []
            def executemany(self, sql, rows): list(rows)
        db = IndexDb()
        populate(db, 'S')
        expected = identity_key(interaction_canonical(case['record'], case['operations'], case['resources']), interaction=True)
        self.assertIsNotNone(expected)
        self.assertEqual(db.key, expected)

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

    def _vector_inputs(self):
        cases = json.loads((ROOT / "tests/contracts/combination-identity-vectors.json").read_text("utf8"))["cases"]
        return copy.deepcopy(next(c for c in cases if c["id"] == "VEC-IC-01"))

    def test_before_key_depends_on_direction_and_offset(self):
        vector = self._vector_inputs()
        def before(first, second, low, high):
            record = copy.deepcopy(vector["record"])
            occurrences = {o["id"]: o for o in record["occurrences"]}
            steps = {s["id"]: s for s in record["steps"]}
            for index, occurrence_id in enumerate((first, second)):
                step_id = f"BEFORE-{index}"
                record["steps"].append(dict(steps[occurrences[occurrence_id]["stepRef"]], id=step_id, edge=100 + index))
                occurrences[occurrence_id]["stepRef"] = step_id
            record["relations"] = [dict(kind="before", domainRef=record["domainRef"], minOffset=low, maxOffset=high,
                                        sourceAnchorRefs=[], **{"from": first, "to": second})]
            return interaction_canonical(record, vector["operations"], vector["resources"])
        forward, backward = before("O-W", "O-R", 1, 1), before("O-R", "O-W", 1, 1)
        self.assertIsNotNone(forward)
        self.assertIsNotNone(backward)
        self.assertNotEqual(forward, backward)
        self.assertIsNone(before("O-W", "O-R", 2, 2))

    def test_phase_is_part_of_key_and_undeclared_phase_is_rejected(self):
        vector = self._vector_inputs()
        operations = copy.deepcopy(vector["operations"])
        operation = next(o for o in operations if o["id"] == "OP-WR")
        operation["phases"].append(dict(operation["phases"][0], id="PH-ACC"))
        record = copy.deepcopy(vector["record"])
        occurrence = next(o for o in record["occurrences"] if o["id"] == "O-W")
        request = interaction_canonical(record, vector["operations"], vector["resources"])
        occurrence["phaseId"] = "PH-ACC"
        accept = interaction_canonical(record, operations, vector["resources"])
        self.assertIsNotNone(accept)
        self.assertNotEqual(accept, request)
        occurrence["phaseId"] = "PH-MISSING"
        self.assertIsNone(interaction_canonical(record, operations, vector["resources"]))
