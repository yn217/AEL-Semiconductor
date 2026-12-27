"""M2-EXP01 (#73): EXP-AT-01 / EXP-AT-03 / EXP-AT-08 / OPC-AT-08, checked against independent oracles.

Candidate evidence only: it shows skeleton counts, symmetric-only merging and the visible unexplored scope.
Independent review and approval are not performed here.
"""
from copy import deepcopy
from itertools import combinations_with_replacement, product
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from combination_identity import interaction_canonical
from combination_skeletons import explore
from exploration_plan import new_cursor, page, scope_statement, skeleton_at, skeleton_count
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_combination_catalog import fixture

VECTORS = {c["id"]: c for c in json.loads(
    (ROOT / "tests/contracts/combination-identity-vectors.json").read_text("utf8"))["cases"]}
BASE = VECTORS["VEC-IC-01"]


def key(record, operations=None, resources=None):
    return interaction_canonical(record, operations or BASE["operations"], resources or BASE["resources"])


def before_record():
    record = deepcopy(BASE["record"])
    record["steps"].append(dict(id="S1", edge=1, domainRef="CLK-FIFO", stimuli=[]))
    record["occurrences"][1]["stepRef"] = "S1"
    record["relations"][0].update(kind="before", minOffset=1, maxOffset=1)
    return record


class Exp01Acceptance(unittest.TestCase):
    def test_exp_at_01_ten_operations_match_an_independent_enumeration(self):
        ops = [f"OP-{i:02d}" for i in range(10)]
        oracle = {"simultaneous_pair": list(combinations_with_replacement(ops, 2)),
                  "ordered_pair": list(product(ops, repeat=2)),
                  "simultaneous_triple": list(combinations_with_replacement(ops, 3))}
        self.assertEqual({k: len(v) for k, v in oracle.items()},
                         {"simultaneous_pair": 55, "ordered_pair": 100, "simultaneous_triple": 220})
        for kind, expected in oracle.items():
            self.assertEqual(skeleton_count(kind, 10), len(expected))
            cursor, got = new_cursor("P", 1), []
            while not cursor["exhausted"]:
                rows, cursor = page(dict(id="P", revision=1), cursor, len(expected),
                                    lambda i: skeleton_at(kind, ops, i), 37)
                got += [r["value"] for r in rows]
            self.assertEqual(got, expected)
            self.assertEqual(len(set(got)), len(got))

    def test_exp_at_03_only_symmetric_same_edge_is_merged(self):
        base = key(BASE["record"])
        self.assertIsNotNone(base)
        self.assertEqual(key(VECTORS["VEC-IC-02"]["record"]), base)
        forward = key(before_record())
        reverse = before_record()
        reverse["occurrences"][0]["stepRef"], reverse["occurrences"][1]["stepRef"] = "S1", "S0"
        reverse["relations"][0].update({"from": "O-R", "to": "O-W"})
        self.assertIsNotNone(forward)
        self.assertIsNotNone(key(reverse))
        self.assertNotEqual(forward, key(reverse))
        self.assertNotEqual(forward, base)
        same_tx = deepcopy(BASE["record"])
        same_tx["occurrences"][1]["transactionLabel"] = same_tx["occurrences"][0]["transactionLabel"]
        self.assertNotEqual(key(same_tx), base)

    def test_exp_at_03_different_resource_is_kept(self):
        operations, resources = deepcopy(BASE["operations"]), deepcopy(BASE["resources"])
        resources[0]["identityAxes"] = [dict(id="BANK", values=["0", "1"])]
        shared = deepcopy(BASE["record"])
        shared["resourceBindings"] = [dict(label="Q", resourceRef="RES-QUEUE", coordinates={"BANK": "0"})]
        split = deepcopy(shared)
        split["resourceBindings"].append(dict(label="Q2", resourceRef="RES-QUEUE", coordinates={"BANK": "1"}))
        split["occurrences"][1]["resourceLabels"] = ["Q2"]
        split["resourceRelations"] = [dict(kind="distinct", leftLabel="Q", rightLabel="Q2")]
        a, b = key(shared, operations, resources), key(split, operations, resources)
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)
        self.assertNotEqual(a, b)

    def test_exp_at_08_opc_at_08_higher_arity_scope_is_never_hidden(self):
        model, entries, _, _ = fixture()
        ids = sorted(r["id"] for r in entries if r.get("kind") == "OperationDefinition")
        self.assertGreaterEqual(len(ids), 2)
        result = explore(model, entries, "simultaneous_triple", ids[:2], size=200)
        self.assertEqual((result["status"], result["evaluated"], result["approved"]), ("skeletons_only", False, False))
        self.assertEqual(result["scope"]["maxArity"], 3)
        kinds = {x["kind"]: x for x in result["scope"]["notEnumerated"]}
        self.assertEqual(set(kinds), {"ordered_triple", "simultaneous_quad", "arity_five_or_more"})
        self.assertIsNone(kinds["arity_five_or_more"]["count"])
        self.assertEqual(kinds["ordered_triple"]["count"], 8)
        partial = explore(model, entries, "simultaneous_pair", ids[:1])
        self.assertEqual(partial["unselectedOperations"], ids[1:])
        ten = scope_statement(10)
        self.assertEqual([e["count"] for e in ten["enumerated"]], [55, 100, 220])
        self.assertEqual([x["count"] for x in ten["notEnumerated"]], [1000, 715, None])

    def test_opc_at_08_contract_cases_with_three_operations_stay_not_run(self):
        cases = json.loads((ROOT / "tests/contracts/operation-combination-cases.json").read_text("utf8"))
        higher = [c for c in cases["cases"] if len(c["operations"]) >= 3]
        self.assertEqual([c["id"] for c in higher], ["OPC-FIFO-06", "OPC-FIFO-08"])
        for case in higher:
            self.assertEqual((case["verificationState"], case["executionState"]), ("not_assessed", "not_run"))
        limit = next(m for m in cases["negativeScenarios"] if m["id"] == "OPC-MUT-04")
        self.assertIn("未探索", limit["expected"])


if __name__ == "__main__":
    unittest.main()
