import json
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from decision_table import DecisionTablePreview, case_id


def literal(n):
    return dict(kind="literal", value=dict(type="integer", value=str(n)), sourceAnchorRefs=["ANC-SPEC"])


def fifo_table():
    axes = [("rst", ["0", "1"]), ("occ", ["empty", "full", "middle"]),
            ("wr", ["0", "1"]), ("rd", ["0", "1"])]
    rules = []
    for reset, occ, wr, rd in product(*(values for _, values in axes)):
        wa = int(reset == "1" and wr == "1" and occ != "full")
        ra = int(reset == "1" and rd == "1" and occ != "empty")
        pre = {"empty": 0, "middle": 4, "full": 8}[occ]
        post = pre + wa - ra if reset == "1" else 0
        selection = dict(rst=reset, occ=occ, wr=wr, rd=rd)
        values = dict(wr_accept=wa, rd_accept=ra, post_occupancy=post, post_rd_valid=ra)
        rules.append(dict(id="R-" + str(len(rules)), selector={k: [v] for k, v in selection.items()},
                          expectations={k: literal(v) for k, v in values.items()},
                          priority=None, priorityAnchorRefs=[]))
    return dict(id="DT-FIFO", profileId="default", axes=[
        dict(id=k, partitions=[dict(id=v) for v in values]) for k, values in axes],
        outputs=[dict(id=k) for k in ("wr_accept", "rd_accept", "post_occupancy", "post_rd_valid")],
        rules=rules)


class DecisionTableTest(unittest.TestCase):
    def test_indexed_rules_match_full_scan_in_source_order(self):
        table = fifo_table()
        table["rules"].extend([
            dict(id="R-ALL", selector={}, expectations={"wr_accept": literal(0)},
                 priority=None, priorityAnchorRefs=[]),
            dict(id="R-PART", selector={"occ": ["full", "empty"], "wr": ["1"]},
                 expectations={"rd_accept": literal(1)}, priority=None, priorityAnchorRefs=[]),
        ])
        preview = DecisionTablePreview(table)
        for row in preview.page(0, 100)["rows"]:
            selection = row["selections"]
            expected = [rule["id"] for rule in table["rules"]
                        if all(selection[axis] in values for axis, values in rule["selector"].items())]
            self.assertEqual([rule["id"] for rule in preview._matches(selection)], expected)
            for cell in row["cells"]:
                self.assertEqual(cell["matchedRuleIds"], [rule["id"] for rule in table["rules"]
                    if rule["id"] in expected and cell["outputId"] in rule["expectations"]])

    def test_large_ordinal_page_is_exact(self):
        table = dict(id="DT-LARGE", profileId="default", rules=[], outputs=[dict(id="out")],
                     axes=[dict(id=f"axis-{i:02}", partitions=[dict(id="0"), dict(id="1")])
                           for i in range(60)])
        preview = DecisionTablePreview(table)
        last = preview.page(2 ** 60 - 1, 20)
        self.assertEqual(last["total"], str(2 ** 60))
        self.assertEqual(len(last["rows"]), 1)
        self.assertEqual(set(last["rows"][0]["selections"].values()), {"1"})
        self.assertIsNone(last["next"])
        filtered = preview.page(2 ** 58 - 1, 20, {"axis-00": "1", "axis-01": "0"})
        self.assertEqual(filtered["total"], str(2 ** 58))
        self.assertEqual(filtered["rows"][0]["selections"]["axis-00"], "1")
        self.assertEqual(filtered["rows"][0]["selections"]["axis-01"], "0")
        self.assertIsNone(filtered["next"])
        self.assertEqual(filtered["rows"][0]["id"], case_id("DT-LARGE", "default", filtered["rows"][0]["selections"]))
        with self.assertRaises(ValueError):
            preview.page(0, 20, {"axis-00": "missing"})

    def test_excessive_ordinal_space_rejected(self):
        table = dict(id="DT-LARGE", profileId="default", rules=[], outputs=[dict(id="out")],
                     axes=[dict(id=f"axis-{i}", partitions=[dict(id="0"), dict(id="1")])
                           for i in range(430)])
        with self.assertRaises(ValueError):
            DecisionTablePreview(table)

    def test_fifo_reference_and_paging(self):
        table = fifo_table()
        preview = DecisionTablePreview(table, verified_rule_ids=[r["id"] for r in table["rules"]])
        rows = []
        start = 0
        while True:
            page = preview.page(start, 5)
            rows.extend(page["rows"])
            if page["next"] is None:
                break
            start = int(page["next"])
        oracle = json.loads((Path(__file__).parent / "fixtures/fifo-decision-reference.json").read_text(encoding="utf8"))
        self.assertEqual(len(rows), len(oracle["rows"]))
        actual = {}
        for row in rows:
            s = row["selections"]
            key = (int(s["rst"]), {"empty": 0, "middle": 4, "full": 8}[s["occ"]], int(s["wr"]), int(s["rd"]))
            self.assertTrue(all(c["specificationState"] == "defined" for c in row["cells"]))
            actual[key] = {c["outputId"]: int(c["expectationCandidates"][0]["value"]["value"]) for c in row["cells"]}
        for ref in oracle["rows"]:
            i = ref["input"]
            self.assertEqual(actual[(i["rst_n"], i["pre_occupancy"], i["wr_en"], i["rd_en"])], ref["expected"])

    def test_unverified_and_conflicting_rules(self):
        table = fifo_table()
        table["rules"].append(dict(id="EXTRA", selector={}, expectations={"wr_accept": literal(7)},
                                   priority=100, priorityAnchorRefs=[]))
        row = DecisionTablePreview(table).page(0, 1)["rows"][0]
        self.assertEqual(row["cells"][0]["specificationState"], "needs_review")
        ids = [r["id"] for r in table["rules"]]
        row = DecisionTablePreview(table, verified_rule_ids=ids).page(0, 1)["rows"][0]
        self.assertEqual(row["cells"][0]["specificationState"], "conflict")
        table["rules"][-1]["priorityAnchorRefs"] = ["ANC-PRIORITY"]
        table["rules"][0]["priority"] = 0
        table["rules"][0]["priorityAnchorRefs"] = ["ANC-PRIORITY"]
        row = DecisionTablePreview(table, verified_rule_ids=ids).page(0, 1)["rows"][0]
        self.assertEqual(row["cells"][0]["expectationCandidates"][0]["value"]["value"], "7")

    def _states(self, table, verified=True):
        ids = [r["id"] for r in table["rules"]] if verified else ()
        preview = DecisionTablePreview(table, verified_rule_ids=ids)
        out = {}
        for row in preview.page(0, 100)["rows"]:
            for cell in row["cells"]:
                out[(tuple(row["selections"].values()), cell["outputId"])] = cell
        return out

    def test_missing_rule_and_contradicting_rule_are_separate_controls(self):
        # D07 (#158, DT-AT-02 / DT-D03): run the controls separately; never mix missing / conflict / no priority basis.
        base = self._states(fifo_table())
        self.assertEqual({c["specificationState"] for c in base.values()}, {"defined"})
        # Control 1: remove one rule -> only that selection becomes a missing (unknown) cell.
        removed = fifo_table()
        gone = removed["rules"].pop(5)
        key = tuple(gone["selector"][a][0] for a in ("occ", "rd", "rst", "wr"))
        missing = self._states(removed)
        changed = {k for k in base if base[k]["specificationState"] != missing[k]["specificationState"]}
        self.assertEqual({k[0] for k in changed}, {key})
        for k in changed:
            self.assertEqual(missing[k]["specificationState"], "unknown")
            self.assertEqual(missing[k]["matchedRuleIds"], [])
        # Control 2: add a contradicting rule on a different selection -> conflict, never unknown.
        added = fifo_table()
        added["rules"].append(dict(id="EXTRA", selector={"occ": ["full"], "wr": ["1"]},
                                   expectations={"wr_accept": literal(9)}, priority=None, priorityAnchorRefs=[]))
        conflict = self._states(added)
        flagged = {k for k, c in conflict.items() if c["specificationState"] == "conflict"}
        self.assertTrue(flagged)
        self.assertEqual({k[1] for k in flagged}, {"wr_accept"})
        self.assertTrue(all(k[0][0] == "full" and k[0][3] == "1" for k in flagged))
        self.assertNotIn("unknown", {c["specificationState"] for c in conflict.values()})
        # Control 3: a priority number without a priority anchor is not a basis for resolution.
        for rule in added["rules"]:
            rule["priority"] = 100 if rule["id"] == "EXTRA" else 0
        no_basis = self._states(added)
        self.assertEqual({k for k, c in no_basis.items() if c["specificationState"] == "conflict"}, flagged)
        # Control 4: priority with an anchor on every rule resolves it, and the winner is the extra rule.
        for rule in added["rules"]:
            rule["priority"] = 100 if rule["id"] == "EXTRA" else 0
            rule["priorityAnchorRefs"] = ["ANC-PRIORITY"]
        resolved = self._states(added)
        self.assertEqual({k: c["expectationCandidates"][0]["value"]["value"] for k, c in resolved.items() if k in flagged},
                         {k: "9" for k in flagged})
        self.assertNotIn("conflict", {c["specificationState"] for c in resolved.values()})
        # Control 5: an agreeing duplicate is not a conflict.
        same = fifo_table()
        same["rules"].append(dict(same["rules"][0], id="DUP"))
        self.assertEqual({c["specificationState"] for c in self._states(same).values()}, {"defined"})

    def test_identity_ignores_display_order_and_rejects_invalid_selector(self):
        self.assertEqual(case_id("DT", "default", {"B": "Y", "A": "X"}),
                         case_id("DT", "default", {"A": "X", "B": "Y"}))
        table = fifo_table()
        table["rules"][0]["selector"]["missing"] = ["X"]
        with self.assertRaises(ValueError):
            DecisionTablePreview(table)
