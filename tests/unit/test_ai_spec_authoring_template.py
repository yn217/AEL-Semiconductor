import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ai_spec_authoring as authoring

def plan():
    return {"id": "plan1"}


class ChapterTemplateAssessment(unittest.TestCase):
    def test_explicit_exclusion_is_reported_without_inventing_a_draft(self):
        p = dict(plan(), chapterApplicability={"interface": {"applicable": False, "reason": "単独IP"}})
        decisions = authoring.chapter_applicability(p)
        drafts = {key: {"items": {name: {"status": "confirmed", "sourceUnitRefs": ["u1"]}
                                  for name in names}}
                  for key, names in authoring.CHAPTER_TEMPLATE.items() if key != "interface"}
        result = authoring.judge_all_chapters(drafts, {"u1": {"fetched": True}}, decisions)
        self.assertTrue(result["complete"])
        interface = next(c for c in result["chapters"] if c["chapterKey"] == "interface")
        self.assertEqual((interface["state"], interface["reason"], interface["draftExists"]),
                         ("not_applicable", "単独IP", False))
        tasks = authoring.build_chapter_tasks(p, {"term": 1}, {"width": 8})
        self.assertEqual(next(t for t in tasks if t["chapterKey"] == "interface")["applicability"],
                         decisions["interface"])

    def test_missing_source_and_unfetched_source_are_distinct(self):
        item = {"status": "confirmed", "sourceUnitRefs": ["table"]}
        self.assertEqual(authoring.judge_item(item, {})["status"], "invalid")
        result = authoring.judge_item(item, {"table": {"fetched": False}})
        self.assertEqual((result["status"], result["diagnostics"]), ("unknown", ["source_not_fetched"]))
        self.assertEqual(authoring.judge_item(item, {"table": {"fetched": True}})["status"], "confirmed")

    def test_invalid_applicability_is_not_silently_ignored(self):
        for entry in ([], {"bogus": {"applicable": True}}, {"scope": "false"},
                      {"scope": {"applicable": False, "reason": " "}}):
            with self.assertRaises(ValueError):
                authoring.chapter_applicability(dict(plan(), chapterApplicability=entry))

    def test_harness_assesses_sidecar_checks_without_publishing(self):
        p = dict(id="P", revision=1, snapshotId="s", profileId="p", componentRef="C",
                 sourceManifestRef="M", chapterTemplateVersion=authoring.TEMPLATE_VERSION,
                 terminologyDigest="d", taskRefs=[])
        units = [dict(id="u", fetched=True, digest="h", snapshotId="s", profileId="p")]
        drafts = [dict(id="D-" + k, chapterKey=k, sections=[], requirementCandidates=[], decisions=[],
                       unresolvedRefs=[], sourceUnitRefs=["u"], reviewState="draft")
                  for k in authoring.CHAPTER_TEMPLATE if k != "interface"]
        checks = {k: {name: dict(status="confirmed", sourceUnitRefs=["u"]) for name in names}
                  for k, names in authoring.CHAPTER_TEMPLATE.items() if k != "interface"}
        result = authoring.evaluate_harness(p, units, drafts, snapshot_id="s", profile_id="p",
            chapter_checks=checks, applicability={"interface": dict(applicable=False, reason="単独IP")})
        self.assertTrue(result["templateAssessment"]["complete"])
        self.assertEqual(result["missingChapters"], [])
        self.assertFalse(result["published"])
        units[0]["fetched"] = False
        result = authoring.evaluate_harness(p, units, drafts, snapshot_id="s", profile_id="p",
            chapter_checks=checks, applicability={"interface": dict(applicable=False, reason="単独IP")})
        self.assertFalse(result["templateAssessment"]["complete"])
        self.assertEqual(result["state"], "blocked")


if __name__ == "__main__":
    unittest.main()
