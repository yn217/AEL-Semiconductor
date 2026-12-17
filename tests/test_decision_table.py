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

    def test_identity_ignores_display_order_and_rejects_invalid_selector(self):
        self.assertEqual(case_id("DT", "default", {"B": "Y", "A": "X"}),
                         case_id("DT", "default", {"A": "X", "B": "Y"}))
        table = fifo_table()
        table["rules"][0]["selector"]["missing"] = ["X"]
        with self.assertRaises(ValueError):
            DecisionTablePreview(table)
