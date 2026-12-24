import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader as model

H = "a" * 64
VERSIONS = {"recordSchemaVersion": 1, "projectSchemaVersion": 1, "apiMajor": 1,
            "indexFormatVersion": 1, "uiSettingsFormatVersion": 1}


def plan():
    target = dict(VERSIONS, indexFormatVersion=2)
    return {
        "type": "MigrationPlan", "id": "MP-1", "sourceVersions": dict(VERSIONS),
        "targetVersions": target, "sourceManifestDigest": H,
        "steps": [{"id": "S1", "transformVersion": "1.0", "targetKind": "Index",
                   "preInvariants": ["ids stable"], "postInvariants": ["ids stable"],
                   "reversible": "unknown"}],
        "affectedRecords": 0, "estimatedBytes": 0, "compatibility": "unknown", "diagnostics": [],
    }


def journal(p):
    return {"type": "MigrationJournal", "id": "MJ-1", "planDigest": model.digest(p),
            "state": "planned", "completedSteps": [], "stagingRoot": "stage/1",
            "backupRef": "backup/1", "preDigest": H}


class SchemaMigrationModelTest(unittest.TestCase):
    def rejects(self, obj, plan_obj=None):
        with self.assertRaises(ValueError):
            model.validate_migration_candidate(obj, plan_obj)

    def test_valid_plan_and_journal(self):
        p = plan()
        model.validate_migration_candidate(p)
        j = journal(p)
        model.validate_migration_candidate(j, p)
        j.update(state="committed", completedSteps=["S1"], postDigest=H)
        model.validate_migration_candidate(j, p)

    def test_versions_are_separate_integers(self):
        p = plan()
        p["sourceVersions"]["recordSchemaVersion"] = "1.0.0"
        self.rejects(p)
        p = plan()
        del p["sourceVersions"]["apiMajor"]
        self.rejects(p)
        p = plan()
        p["sourceVersions"]["uiSettingsFormatVersion"] = 0
        self.rejects(p)

    def test_unknown_fields_rejected(self):
        p = plan()
        p["extra"] = 1
        self.rejects(p)
        p = plan()
        p["steps"][0]["extra"] = 1
        self.rejects(p)
        j = journal(plan())
        j["extra"] = 1
        self.rejects(j)

    def test_step_requires_all_fields(self):
        for key in plan()["steps"][0]:
            p = plan()
            del p["steps"][0][key]
            self.rejects(p)
        p = plan()
        p["steps"][0]["preInvariants"] = []
        self.rejects(p)
        p = plan()
        p["steps"][0]["reversible"] = "maybe"
        self.rejects(p)

    def test_compatibility_and_digest_boundaries(self):
        p = plan()
        p["compatibility"] = "patch"
        self.rejects(p)
        p = plan()
        p["sourceManifestDigest"] = "A" * 64
        self.rejects(p)
        p = plan()
        p["estimatedBytes"] = -1
        self.rejects(p)

    def test_downgrade_and_duplicate_steps_rejected(self):
        p = plan()
        p["targetVersions"]["recordSchemaVersion"] = 0
        self.rejects(p)
        p = plan()
        p["targetVersions"] = dict(VERSIONS, recordSchemaVersion=1)
        p["sourceVersions"]["recordSchemaVersion"] = 2
        self.rejects(p)
        p = plan()
        p["steps"].append(copy.deepcopy(p["steps"][0]))
        self.rejects(p)

    def test_journal_states_and_plan_binding(self):
        p = plan()
        j = journal(p)
        j["state"] = "done"
        self.rejects(j)
        j = journal(p)
        j["planDigest"] = "b" * 64
        self.rejects(j, p)
        j = journal(p)
        j["completedSteps"] = ["S9"]
        self.rejects(j, p)
        j = journal(p)
        j["completedSteps"] = ["S1", "S1"]
        self.rejects(j)
        j = journal(p)
        del j["backupRef"]
        self.rejects(j)
        self.rejects({"type": "Other"})


if __name__ == "__main__":
    unittest.main()
