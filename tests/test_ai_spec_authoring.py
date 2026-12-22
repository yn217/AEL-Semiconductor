from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_spec_authoring as a


def full(key, **over):
    items = {n: {"status": "confirmed", "sourceUnitRefs": ["su1"]} for n in a.CHAPTER_TEMPLATE[key]}
    items.update(over)
    return {"items": items}


class ChapterTemplateTest(unittest.TestCase):
    def test_nine_chapters_with_required_items(self):
        self.assertEqual(len(a.CHAPTER_TEMPLATE), 9)
        self.assertEqual(a.CHAPTER_TEMPLATE["interaction"], ("同時", "順序", "重複", "優先", "同一/異資源"))

    def test_all_confirmed_chapter(self):
        self.assertEqual(a.judge_chapter("scope", full("scope"))["state"], "confirmed")

    def test_existing_empty_chapter_not_confirmed(self):
        r = a.judge_chapter("scope", {"items": {}})
        self.assertEqual(r["state"], "unknown")
        self.assertTrue(all(i["status"] == "unknown" for i in r["items"].values()))

    def test_confirmed_without_source_is_invalid(self):
        r = a.judge_chapter("scope", full("scope", **{"前提": {"status": "confirmed"}}))
        self.assertEqual(r["state"], "invalid")

    def test_not_applicable_needs_reason(self):
        bad = a.judge_chapter("scope", full("scope", **{"依存IP": {"status": "not_applicable", "reason": " "}}))
        self.assertEqual(bad["state"], "invalid")
        ok = a.judge_chapter("scope", full("scope", **{"依存IP": {"status": "not_applicable", "reason": "単独IP"}}))
        self.assertEqual(ok["state"], "confirmed")

    def test_tbd_stays_unknown_and_unsupported_flagged(self):
        r = a.judge_chapter("normal", full("normal", **{"応答": {"status": "tbd"}, "完了": {"status": "ok"}}))
        self.assertEqual(r["state"], "unknown")
        self.assertEqual(r["items"]["完了"]["diagnostics"], ["unsupported_status"])

    def test_unknown_chapter_key_rejected(self):
        with self.assertRaises(ValueError):
            a.judge_chapter("bogus")

    def test_all_chapters_record_missing_as_unjudged(self):
        r = a.judge_all_chapters({"scope": full("scope"), "extra": {}})
        self.assertEqual(len(r["chapters"]), 9)
        self.assertEqual([c["state"] for c in r["chapters"]].count("unjudged"), 8)
        self.assertFalse(r["complete"])
        self.assertEqual(r["unknownChapterKeys"], ["extra"])

    def test_complete_only_when_all_confirmed(self):
        r = a.judge_all_chapters({k: full(k) for k in a.CHAPTER_TEMPLATE})
        self.assertTrue(r["complete"])

    def test_tasks_independent_with_pinned_versions(self):
        t = a.build_chapter_tasks("p1", {"w": 1}, {"clk": 1})
        self.assertEqual(len({x["id"] for x in t}), 9)
        self.assertEqual(len({x["terminologyDigest"] for x in t}), 1)
        self.assertEqual(len({x["sharedInterfaceDigest"] for x in t}), 1)
        self.assertNotEqual(t[0]["terminologyDigest"],
                            a.build_chapter_tasks("p1", {"w": 2}, {"clk": 1})[0]["terminologyDigest"])
        with self.assertRaises(ValueError):
            a.build_chapter_tasks("p1", {}, {}, template_version="old")

    def test_cycle_keeps_candidates_and_awaits_approval(self):
        r = a.resolve_cross_references({"normal": ["interaction"], "interaction": ["normal", "scope"],
                                        "scope": [], "interface": ["nowhere"]})
        self.assertEqual(r["cyclicChapters"], ["interaction", "normal"])
        self.assertEqual(r["candidates"]["interaction"], ["normal", "scope"])
        self.assertEqual(r["state"]["normal"], "awaiting_approval")
        self.assertEqual(r["state"]["scope"], "resolved")
        self.assertEqual(r["unknownReferences"], ["nowhere"])

    def test_self_reference_is_cycle(self):
        self.assertEqual(a.resolve_cross_references({"scope": ["scope"]})["cyclicChapters"], ["scope"])


if __name__ == "__main__":
    unittest.main()
