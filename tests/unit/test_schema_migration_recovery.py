"""Recovery must preserve unrelated generations and reject altered step evidence."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from unit.test_schema_migration import Base, STEP, sm


class RecoveryTests(Base):
    def test_unrelated_generation_is_not_quarantined(self):
        unrelated = self.root / "generations" / "g0099"
        unrelated.mkdir()
        (unrelated / "keep.json").write_text('{"keep":true}', encoding="utf8")
        sm._save_journal(self.root, dict(id="mig-x", state="publishing", newGeneration="g0099",
                         sourceGeneration="g0001", preDigest=sm.digest(sm.manifest(sm.open_current(self.root)))))
        with self.assertRaises(sm.RecoveryRequired):
            sm.recover_store(self.root)
        self.assertTrue((unrelated / "keep.json").exists())
        with self.assertRaises(sm.RecoveryRequired):
            sm.open_current(self.root)

    def test_replay_rejects_tampered_step_hash(self):
        plan, journal = self.run_migration()
        journal["completedSteps"][1]["outputHash"] = "invalid"
        sm._save_journal(self.root, journal)
        with self.assertRaises(sm.RecoveryRequired):
            sm.migrate(self.root, plan["planDigest"], [STEP], 2, confirmed_by="reviewer")

    def test_recovery_rejects_tampered_published_generation(self):
        _, journal = self.run_migration()
        journal["state"] = "publishing"
        journal["completedSteps"].pop()
        sm._save_journal(self.root, journal)
        (self.root / "generations" / journal["newGeneration"] / "reqs.json").write_text('{}', encoding="utf8")
        with self.assertRaises(sm.RecoveryRequired):
            sm.recover_store(self.root)


if __name__ == "__main__":
    unittest.main()
