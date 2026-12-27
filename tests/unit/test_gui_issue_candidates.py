import unittest

from tools.gui_issue_candidates import extract, ISSUES, sha


def fixtures():
    return [dict(number=n, title=f"[GUI-{n-642:03d}] test",
                 body="承認を自動化しない。\n| 規則 | 内容 |\n|---|---|\n| R1 | 根拠を保持 |\n"
                      + chr(96)*3 + "\n表示する。\n" + chr(96)*3,
                 updatedAt="2026-01-01T00:00:00Z", url=f"https://example.test/issues/{n}")
            for n in ISSUES]


class GuiIssueCandidatesTest(unittest.TestCase):
    def test_exact_source_and_revision_are_preserved(self):
        records = fixtures()
        result = extract(records)
        self.assertFalse(result["complete"])
        self.assertFalse(result["executed"])
        first = result["candidates"][:2]
        self.assertEqual([c["sourceKind"] for c in first], ["rule-candidate", "table-row"])
        self.assertEqual([c["sourceLine"] for c in first], [1, 4])
        self.assertEqual(first[0]["revisionDigest"], sha(records[0]["body"]))
        self.assertEqual(first[0]["sourceText"], "承認を自動化しない。")

    def test_incomplete_or_misidentified_sources_fail(self):
        with self.assertRaises(ValueError):
            extract(fixtures()[:-1])
        records = fixtures()
        records[0]["title"] = "[GUI-002] wrong"
        with self.assertRaises(ValueError):
            extract(records)
