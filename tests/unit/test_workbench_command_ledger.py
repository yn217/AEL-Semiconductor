"""Check the Workbench command ledger (issue 2 placement rules) without a browser."""
import json
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEDGER = json.loads((ROOT / "tests/contracts/workbench-command-ledger.json").read_text(encoding="utf-8"))
CMDS = LEDGER["commands"]


def validate(cmds, layers=LEDGER["layers"], tabs=LEDGER["workTabs"]):
    errors = []
    ids = Counter(c["id"] for c in cmds)
    errors += [f"duplicate id {i}" for i, n in ids.items() if n > 1]
    for c in cmds:
        if str(c.get("layer")) not in layers:
            errors.append(f"{c['id']}: bad layer")
        if c.get("tab") not in tabs:
            errors.append(f"{c['id']}: bad tab")
        if not c.get("group") or not c.get("from"):
            errors.append(f"{c['id']}: group/from missing")
        if c["id"] in ("review.approve", "review.reject") and \
                (c.get("layer") != 5 or c.get("group") != "review-drawer"):
            errors.append(f"{c['id']}: approve/reject outside review drawer")
        if "bottom" in c.get("group", "") or "status" in c.get("group", ""):
            errors.append(f"{c['id']}: operation placed on bottom bar")
        if c.get("entry") == "menu" and c.get("layer") != 1:
            errors.append(f"{c['id']}: menu entry outside layer 1")
        if "demo" in c["id"] and c.get("entry") != "menu":
            errors.append(f"{c['id']}: demo must be isolated in menu")
    primaries = Counter((c["layer"], c["group"].split(".")[0], c["tab"])
                        for c in cmds if c.get("primary"))
    errors += [f"multiple primary in {k}" for k, n in primaries.items() if n > 1]
    return errors


class CommandLedger(unittest.TestCase):
    def test_ledger_is_valid(self):
        self.assertEqual(validate(CMDS), [])

    def test_all_layers_and_tabs_used(self):
        self.assertEqual({str(c["layer"]) for c in CMDS}, set(LEDGER["layers"]))
        self.assertTrue(set(LEDGER["workTabs"]) <= {c["tab"] for c in CMDS})

    def test_issue_mapping_examples(self):
        by = {c["id"]: c for c in CMDS}
        self.assertEqual(by["compare.swap"]["layer"], 2)
        self.assertEqual(by["pane.maximize"]["layer"], 3)
        self.assertEqual(by["app.demo.inject"]["entry"], "menu")
        self.assertEqual(by["review.approve"]["group"], "review-drawer")
        self.assertEqual(by["gap.export.csv"]["tab"], "gap-exploration")
        self.assertEqual(len([c for c in CMDS if c["group"] == "work-tabs"]), 5)

    def test_detects_violations(self):
        base = {"layer": 2, "group": "g", "tab": "all", "from": ["x"]}
        bad = [dict(base, id="a"), dict(base, id="a"),
               dict(base, id="review.approve"),
               dict(base, id="p1", primary=True), dict(base, id="p2", primary=True),
               dict(base, id="app.demo.x", layer=1)]
        text = " ".join(validate(bad))
        for needle in ("duplicate id a", "review.approve", "multiple primary", "demo must"):
            self.assertIn(needle, text)


DOCS = {n: (ROOT / "docs" / f).read_text(encoding="utf-8") for n, f in {
    "03": "03-workbench.md", "06": "06-viewer-wireframes.md",
    "07": "07-workbench-interaction-detail.md", "23": "23-workbench-visual-system.md"}.items()}
LEDGER_REF = "workbench-command-ledger"


def docs_gaps(docs):
    gaps = [f"docs/{n} lacks ledger reference" for n, t in docs.items() if LEDGER_REF not in t]
    if "[関連RTL 3] [関連SVA 1]" in docs["06"]:
        gaps.append("06 bottom operation buttons remain")
    if "Workbench/Matrix/Verification/Review" in docs["23"]:
        gaps.append("23 App bar still lists old nav items")
    return gaps


class DocsReferenceLedger(unittest.TestCase):
    def test_detector_flags_unrevised_docs(self):
        docs = {k: "x" for k in DOCS}
        docs["06"] = "[関連RTL 3] [関連SVA 1]"
        docs["23"] = "Workbench/Matrix/Verification/Review"
        text = " ".join(docs_gaps(docs))
        for needle in ("docs/03 lacks", "06 bottom", "23 App bar"):
            self.assertIn(needle, text)

    def test_detector_accepts_revised_docs(self):
        self.assertEqual(docs_gaps({k: LEDGER_REF for k in DOCS}), [])

    # docs/ は仕様正本のため本作業では改訂しない。改訂と契約レビュー後に外す。
    @unittest.expectedFailure
    def test_docs_03_06_07_23_reference_ledger(self):
        self.assertEqual(docs_gaps(DOCS), [])


if __name__ == "__main__":
    unittest.main()
