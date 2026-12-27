from itertools import combinations, product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from interaction_cases import classify_interaction_pairs

LABELS = ("a", "b", "c")
DOMAINS = ("WCLK", "RCLK")
OPS = {d: {"phases": [dict(id="p", domainRef=d)]} for d in DOMAINS}


def oracle_resource(la, lb, relations):
    """Model enumeration: label -> resource assignments (3 resources) that satisfy every declared relation."""
    if la is None or lb is None:
        return "unbound"
    models = [m for m in product(range(len(LABELS)), repeat=len(LABELS))
              if all((m[LABELS.index(x)] == m[LABELS.index(y)]) == (k == "same") for x, y, k in relations)]
    if not models:
        return None
    verdicts = {m[LABELS.index(la)] == m[LABELS.index(lb)] for m in models}
    return "same" if verdicts == {True} else "distinct" if verdicts == {False} else "unknown"


def build_case(domains, labels, relations):
    steps, occurrences, edges = [], [], {}
    for i, (domain, label) in enumerate(zip(domains, labels)):
        edge = edges[domain] = edges.get(domain, -1) + 1
        steps.append(dict(id=f"S{i}", edge=edge, domainRef=domain))
        occ = dict(id=f"O{i}", operationId=domain, phaseId="p", stepRef=f"S{i}")
        if label is not None:
            occ["resourceLabel"] = label
        occurrences.append(occ)
    return dict(steps=steps, occurrences=occurrences, relations=[],
                resourceBindings=[dict(label=x) for x in LABELS],
                resourceRelations=[dict(leftLabel=x, rightLabel=y, kind=k) for x, y, k in relations],
                expectations=[])


class FiniteOracleTest(unittest.TestCase):
    def test_pair_pages_match_independent_combinations_and_leave_higher_order_unexpanded(self):
        case = build_case(('WCLK', 'RCLK') * 10, ('a', 'b') * 10, [('a', 'b', 'distinct')])
        expected = list(combinations(sorted(o['id'] for o in case['occurrences']), 2))
        found, cursor = [], 0
        while cursor is not None:
            page = classify_interaction_pairs(case, OPS, start=cursor, size=13)
            self.assertEqual(page['totalPairs'], len(expected))
            self.assertEqual(page['expansion'], 'three_or_more_unexpanded')
            found.extend(tuple(row['occurrences']) for row in page['pairs'])
            cursor = page['next']
        self.assertEqual(found, expected)
        with self.assertRaises(ValueError):
            classify_interaction_pairs(case, OPS, start=len(expected) + 1)

    def test_edges_transactions_and_resources_are_independent(self):
        case = build_case(('WCLK', 'WCLK'), ('a', 'b'), [('a', 'b', 'distinct')])
        a, b = case['occurrences']
        a['transactionRef'], b['transactionRef'] = 'T1', 'T2'
        b['stepRef'] = a['stepRef']
        pair = classify_interaction_pairs(case, OPS)['pairs'][0]
        self.assertEqual((pair['edgeRelation'], pair['transaction'], pair['resource']),
                         ('same_edge', 'distinct', 'distinct'))
        b['stepRef'] = 'S1'
        b['transactionRef'] = 'T1'
        pair = classify_interaction_pairs(case, OPS)['pairs'][0]
        self.assertEqual((pair['edgeRelation'], pair['transaction'], pair['resource']),
                         ('before', 'same', 'distinct'))
        del b['transactionRef']
        self.assertEqual(classify_interaction_pairs(case, OPS)['pairs'][0]['transaction'], 'unknown')

    def test_all_resource_relation_sets_match_model_enumeration(self):
        """REM-035 / OPC-AT-09: 27 relation sets x 3 label pairs checked against an independent model-enumeration oracle."""
        pairs = list(combinations(LABELS, 2))
        checked = rejected = 0
        for kinds in product((None, "same", "distinct"), repeat=len(pairs)):
            relations = [(x, y, k) for (x, y), k in zip(pairs, kinds) if k]
            case = build_case(("WCLK", "WCLK"), (None, None), relations)
            if oracle_resource("a", "b", relations) is None:
                case["occurrences"][0]["resourceLabel"] = "a"
                case["occurrences"][1]["resourceLabel"] = "b"
                with self.subTest(relations=relations), self.assertRaises(ValueError):
                    classify_interaction_pairs(case, OPS)
                rejected += 1
                continue
            for la, lb in product(LABELS + (None,), repeat=2):
                case = build_case(("WCLK", "WCLK"), (la, lb), relations)
                got = classify_interaction_pairs(case, OPS)["pairs"][0]["resource"]
                with self.subTest(relations=relations, labels=(la, lb)):
                    self.assertEqual(got, oracle_resource(la, lb, relations))
                checked += 1
        self.assertEqual(rejected, 3)  # two "same" plus the third pair "distinct"
        self.assertEqual(checked, 24 * 16)

    def test_all_domain_assignments_and_counts_match_oracle(self):
        """Every domain assignment for 1-4 occurrences: timing is by domain equality only, never by edge number."""
        for n in range(2, 5):
            for domains in product(DOMAINS, repeat=n):
                case = build_case(domains, (None,) * n, [])
                result = classify_interaction_pairs(case, OPS)
                expected = {(f"O{i}", f"O{j}"): "same_domain" if domains[i] == domains[j] else "cross_domain_unexpanded"
                            for i, j in combinations(range(n), 2)}
                with self.subTest(domains=domains):
                    self.assertEqual({tuple(p["occurrences"]): p["timing"] for p in result["pairs"]}, expected)
                    self.assertEqual(result["expansion"], "pair" if n == 2 else "three_or_more_unexpanded")
                    self.assertFalse(result["behaviorVerified"])

    def test_oracle_rejects_a_wrong_expectation(self):
        # Negative control: the oracle disagrees with a deliberately wrong claim (distinct pair is not "same").
        rel = [("a", "b", "distinct")]
        self.assertEqual(oracle_resource("a", "b", rel), "distinct")
        self.assertNotEqual(oracle_resource("a", "c", rel), "distinct")
        self.assertIsNone(oracle_resource("a", "b", rel + [("a", "b", "same")]))


if __name__ == "__main__":
    unittest.main()
