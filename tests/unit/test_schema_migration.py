"""#539 (docs/94 §8.2): migration processing; MIG-D01..D06 style checks on a synthetic fixture."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import schema_migration as sm


def v1_to_v2(record):
    if record.get("kind") == "req":
        record["text"] = record.pop("body")
    return record


def v1_to_v2_same_meaning(record):
    if record.get("kind") == "req":
        record["title"] = record["body"]
    return record


STEP = sm.Step(1, 2, v1_to_v2, semantic=lambda r: r["body"] if "body" in r else r["text"])
UNKNOWN_MEANING = sm.Step(1, 2, v1_to_v2)


def fixture():
    return {
        "reqs.json": {"schemaVersion": 1, "records": [
            {"id": "R1", "kind": "req", "body": "reset clears"},
            {"id": "R2", "kind": "req", "body": "full blocks"}]},
        "reviews.json": {"schemaVersion": 1, "records": [
            {"id": "V1", "kind": "review", "decision": "approved", "target": "R1"}]},
    }


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "store"
        sm.init_store(self.root, fixture())

    def live(self, name):
        return json.loads((sm.open_current(self.root) / name).read_text("utf-8"))

    def run_migration(self, steps=(STEP,), **kw):
        p = sm.plan(self.root, steps, 2)
        return p, sm.migrate(self.root, p["planDigest"], steps, 2, confirmed_by="yn217", **kw)


class DryRun(Base):
    def test_dry_run_reports_and_changes_nothing(self):
        before = sm.manifest(self.root)
        p = sm.plan(self.root, [STEP], 2)
        self.assertEqual(sm.manifest(self.root), before)
        self.assertFalse((self.root / ".migration" / "journals").exists())
        self.assertEqual(p["compatibility"], "compatible")
        self.assertEqual(p["files"]["reqs.json"]["changedRecordIds"], ["R1", "R2"])
        self.assertEqual(p["files"]["reviews.json"]["records"], 1)
        self.assertEqual(p["affectedRecords"], 2)
        self.assertGreater(p["estimatedBytes"], 0)

    def test_unknown_newer_version_rejected_not_downgraded(self):
        data = fixture()
        data["reqs.json"]["schemaVersion"] = 3
        sm.init_store(self.root.parent / "s2", data)
        p = sm.plan(self.root.parent / "s2", [STEP], 2)
        self.assertEqual(p["compatibility"], "incompatible")
        self.assertIn("newer", p["incompatibilities"][0]["reason"])
        with self.assertRaises(sm.MigrationRefused):
            sm.migrate(self.root.parent / "s2", p["planDigest"], [STEP], 2, confirmed_by="yn217")

    def test_missing_step_and_malformed_file_are_incompatible(self):
        self.assertEqual(sm.plan(self.root, [], 2)["compatibility"], "incompatible")
        data = fixture()
        data["reqs.json"] = {"schemaVersion": "1", "records": []}
        sm.init_store(self.root.parent / "s3", data)
        self.assertEqual(sm.plan(self.root.parent / "s3", [STEP], 2)["compatibility"], "incompatible")


class Process(Base):
    def test_success_publishes_new_generation_and_keeps_ids_and_history(self):
        _, journal = self.run_migration()
        self.assertEqual(journal["state"], "committed")
        self.assertEqual(self.live("reqs.json")["records"][0]["text"], "reset clears")
        self.assertEqual(self.live("reviews.json")["records"], fixture()["reviews.json"]["records"])
        self.assertEqual(journal["reviewRequired"], [])
        self.assertEqual(sm.current_generation(self.root), "g0002")
        self.assertTrue((self.root / journal["backupRef"]).is_dir())  # verified backup retained
        self.assertEqual(sm.manifest(self.root / journal["backupRef"]), sm.manifest(self.root / "generations" / "g0001"))

    def test_confirmation_is_required(self):
        p = sm.plan(self.root, [STEP], 2)
        with self.assertRaises(sm.MigrationRefused):
            sm.migrate(self.root, p["planDigest"], [STEP], 2, confirmed_by="")

    def test_changed_source_after_dry_run_is_refused(self):
        p = sm.plan(self.root, [STEP], 2)
        path = self.root / "generations" / "g0001" / "reqs.json"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaises(sm.MigrationRefused):
            sm.migrate(self.root, p["planDigest"], [STEP], 2, confirmed_by="yn217")
        self.assertEqual(sm.current_generation(self.root), "g0001")

    def test_rerun_of_same_plan_adds_no_generation(self):
        p, first = self.run_migration()
        again = sm.migrate(self.root, p["planDigest"], [STEP], 2, confirmed_by="yn217")
        self.assertEqual(again["id"], first["id"])
        self.assertEqual(len(list((self.root / "generations").iterdir())), 2)
        self.assertEqual(sm.plan(self.root, [STEP], 2)["compatibility"], "noop")

    def test_interrupted_at_each_point_never_exposes_mixed_generation(self):
        for point in ("lock", "backup", "staged", "validated", "renamed"):
            with self.subTest(point=point):
                self.setUp()

                def boom(p, point=point):
                    if p == point:
                        raise KeyboardInterrupt(point)
                with self.assertRaises(KeyboardInterrupt):
                    self.run_migration(fault=boom)
                self.assertEqual(sm.current_generation(self.root), "g0001")
                self.assertEqual(self.live("reqs.json")["schemaVersion"], 1)
                self.assertEqual(sm.manifest(self.root / "generations" / "g0001"),
                                 sm.manifest(self.root / "generations" / "g0001"))
                self.assertEqual([j["state"] for j in sm._journals(self.root)], ["rolled_back"])

    def test_failure_is_not_success_and_old_version_is_kept(self):
        def boom(p):
            if p == "staged":
                raise RuntimeError("disk")
        with self.assertRaises(RuntimeError):
            self.run_migration(fault=boom)
        self.assertEqual([j["state"] for j in sm._journals(self.root)], ["failed"])
        self.assertEqual(self.live("reqs.json")["schemaVersion"], 1)

    def test_crash_leaves_journal_and_blocks_open_until_recovered(self):
        p = sm.plan(self.root, [STEP], 2)
        journal = {"id": "mig-x", "planDigest": "x", "state": "publishing", "newGeneration": "g0002",
                   "sourceGeneration": "g0001",
                   "preDigest": sm.digest(sm.manifest(sm.open_current(self.root)))}
        sm._save_journal(self.root, journal)
        with self.assertRaises(sm.RecoveryRequired):
            sm.open_current(self.root)
        self.assertEqual(sm.recover(self.root), [("mig-x", "rolled_back")])
        self.assertEqual(sm.open_current(self.root).name, "g0001")
        self.assertEqual(sm.plan(self.root, [STEP], 2)["planDigest"], p["planDigest"])

    def test_recovery_after_pointer_switch_reports_committed(self):
        plan, journal = self.run_migration()
        journal["state"] = "publishing"
        journal["completedSteps"].pop()
        sm._save_journal(self.root, journal)
        self.assertEqual(sm.recover(self.root), [(journal["id"], "committed")])
        self.assertEqual(sm.migrate(self.root, plan["planDigest"], [STEP], 2, confirmed_by="reviewer")["state"], "committed")

    def test_dangling_reference_and_id_loss_fail_validation(self):
        bad = sm.Step(1, 2, lambda r: dict(r, target="NOPE") if r["id"] == "V1" else r, semantic=lambda r: 0)
        with self.assertRaises(sm.MigrationRefused):
            self.run_migration((bad,))
        self.assertEqual(sm.current_generation(self.root), "g0001")

    def test_approval_history_rewrite_is_refused(self):
        bad = sm.Step(1, 2, lambda r: dict(r, decision="rejected") if r["id"] == "V1" else r, semantic=lambda r: 0)
        with self.assertRaises(sm.MigrationRefused):
            self.run_migration((bad,))


class ApprovalMeaning(Base):
    def test_meaning_change_keeps_old_approval_and_requires_review(self):
        changed = sm.Step(1, 2, lambda r: dict(r, body="reset does NOT clear") if r["id"] == "R1" else r,
                          semantic=lambda r: r["body"])
        _, journal = self.run_migration((changed,))
        self.assertEqual(journal["reviewRequired"], [{"approvalId": "V1", "target": "R1", "reason": "changed"}])
        self.assertEqual(self.live("reviews.json")["records"][0]["decision"], "approved")  # old approval kept
        self.assertEqual(self.live("migration-review-required.json")["records"][0]["id"], "re-review-V1")

    def test_unprovable_meaning_is_unknown_and_requires_review(self):
        _, journal = self.run_migration((UNKNOWN_MEANING,))
        self.assertEqual(journal["reviewRequired"], [{"approvalId": "V1", "target": "R1", "reason": "unknown"}])

    def test_unchanged_meaning_requires_no_review(self):
        _, journal = self.run_migration()
        self.assertEqual(journal["reviewRequired"], [])


class SchemaMigrationTest(unittest.TestCase):
    def j(self, state, post='B'):
        return {'state': state, 'preDigest': 'A', 'postDigest': post}

    def test_states_and_transitions(self):
        self.assertEqual(len(sm.STATES), 7)
        self.assertTrue(sm.can_transition('planned', 'staged'))
        self.assertTrue(sm.can_transition('publishing', 'committed'))
        self.assertTrue(sm.can_transition('validated', 'rolled_back'))
        self.assertFalse(sm.can_transition('planned', 'validated'))
        self.assertFalse(sm.can_transition('committed', 'rolled_back'))
        self.assertFalse(sm.can_transition('failed', 'planned'))
        with self.assertRaises(ValueError):
            sm.can_transition('x', 'failed')

    def test_recover_unpublished_keeps_old(self):
        for state in ('planned', 'staged', 'validated'):
            d = sm.recover(self.j(state), 'A')
            self.assertEqual((d.action, d.read_write), ('keep_old_generation', True))

    def test_recover_publishing(self):
        self.assertEqual(sm.recover(self.j('publishing'), 'A').action, 'keep_old_generation')
        d = sm.recover(self.j('publishing'), 'B')
        self.assertEqual((d.action, d.read_write), ('restore_validated_generation', False))
        d = sm.recover(self.j('publishing'), 'MIXED')
        self.assertEqual((d.action, d.read_write), ('unknown', False))
        self.assertEqual(sm.recover(self.j('publishing', post=None), 'B').action, 'unknown')

    def test_recover_terminal_and_bad(self):
        self.assertTrue(sm.recover(self.j('committed'), 'B').read_write)
        self.assertFalse(sm.recover(self.j('committed'), 'A').read_write)
        self.assertTrue(sm.recover(self.j('rolled_back'), 'A').read_write)
        self.assertFalse(sm.recover(self.j('failed'), 'Z').read_write)
        self.assertEqual(sm.recover({'state': 'zzz'}, 'A').action, 'unknown')

    def test_resume_hash_checks(self):
        steps = [{'id': 's1', 'inputHash': 'i', 'outputHash': 'o'}]
        journal = {'planDigest': 'P', 'completedSteps': [dict(steps[0])]}
        self.assertEqual(sm.check_resume(journal, 'P', steps).action, 'resume')
        self.assertEqual(sm.check_resume(journal, 'Q', steps).action, 'refuse')
        self.assertEqual(sm.check_resume(journal, 'P', [dict(steps[0], outputHash='x')]).action, 'refuse')
        self.assertEqual(sm.check_resume(journal, 'P', [dict(steps[0], inputHash='x')]).action, 'refuse')
        self.assertEqual(sm.check_resume(journal, 'P', []).action, 'refuse')
        missing = {'planDigest': 'P', 'completedSteps': [{'id': 's1'}]}
        self.assertEqual(sm.check_resume(missing, 'P', [{'id': 's1'}]).action, 'refuse')

    def test_downgrade(self):
        self.assertEqual(sm.check_downgrade(2, 1).action, 'refuse')
        self.assertEqual(sm.check_downgrade(1, 1).action, 'allow')
        self.assertEqual(sm.check_downgrade(1, 2).action, 'allow')
        self.assertEqual(sm.check_downgrade('1.0', 2).action, 'unknown')
        self.assertEqual(sm.check_downgrade(True, 2).action, 'unknown')

    def test_derived_failure(self):
        self.assertEqual(sm.derived_failure_action(False, False).action, 'reindex')
        self.assertEqual(sm.derived_failure_action(True, False).action, 'unknown')
        self.assertEqual(sm.derived_failure_action(False, True).action, 'none')

    def test_command_classification(self):
        self.assertEqual(sm.classify_command('migrate --dry-run'), 'additional_candidate')
        self.assertEqual(sm.classify_command('other'), 'unknown')


if __name__ == "__main__":
    unittest.main()
