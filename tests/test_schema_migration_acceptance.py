"""Issue #541 / docs/94 acceptance: MIG-D01..D07, SYS-94-01..04.

Expected values come from docs/94 and tests/contracts/system-integration-*.json,
not from implementation output. The canonical-record migration module
`schema_migration` does not exist yet (#538-#540); tests that need it FAIL
(never skip) until it lands. Proposed interface used here (not yet reviewed):
  make_plan(root) -> dict(planDigest, affectedRecords, diagnostics)   # read-only
  apply(root, plan, stop_after=None) -> journal dict(state, planDigest)
  recover(root) -> journal dict
  rebuild_index(root) -> path
  raises schema_migration.MigrationRejected(code) on rejection
Fixture: <root>/records/<id>.json {schemaVersion,id,kind,refs}, <root>/approvals/<id>.json
{id,target,approvedDigest}, <root>/history.jsonl.
Run: python tests/test_schema_migration_acceptance.py
"""
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests/contracts"))
import index_migration as im  # noqa: E402
from check_index_migration import build  # noqa: E402

try:
    import schema_migration as sm
except ImportError:
    sm = None

CASES = json.loads((ROOT / "tests/contracts/system-integration-detail-cases.json").read_text(encoding="utf-8"))["cases"]
ORACLES = {c["id"]: c for c in json.loads((ROOT / "tests/contracts/system-integration-oracles.json").read_text(encoding="utf-8"))["cases"]}


def digests(root):
    root = Path(root)
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


def canon(root):
    return {k: v for k, v in digests(root).items() if k.startswith(("records", "approvals")) or k == "history.jsonl"}


def write_rec(root, i, kind, refs, version=1, **extra):
    (Path(root) / "records" / f"{i}.json").write_text(
        json.dumps({"schemaVersion": version, "id": i, "kind": kind, "refs": refs, **extra}), encoding="utf-8")


def make_fixture(root, version=1):
    root = Path(root)
    (root / "records").mkdir(parents=True)
    (root / "approvals").mkdir()
    write_rec(root, "REQ-1", "Requirement", [], version)
    write_rec(root, "TC-1", "TestCase", ["REQ-1"], version)
    (root / "approvals" / "A-1.json").write_text(
        json.dumps({"id": "A-1", "target": "REQ-1", "approvedDigest": "d1"}), encoding="utf-8")
    (root / "history.jsonl").write_text('{"seq":1,"event":"approved","id":"A-1"}\n', encoding="utf-8")
    return root


def versions(root):
    return {json.loads(p.read_text(encoding="utf-8"))["schemaVersion"] for p in (Path(root) / "records").glob("*.json")}


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)

    def need(self):
        if sm is None:
            self.fail("schema_migration module not implemented (#538-#540); acceptance not met")
        return sm

    def reject(self, code, fn, *a, **k):
        m = self.need()
        with self.assertRaises(m.MigrationRejected) as c:
            fn(*a, **k)
        self.assertEqual(c.exception.code, code)


class MigD01(Base):
    @unittest.expectedFailure
    def test_dry_run_leaves_every_canonical_hash_unchanged(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        before = digests(r)
        self.assertTrue(m.make_plan(r)["planDigest"])
        self.assertEqual(digests(r), before)

    @unittest.expectedFailure
    def test_fault_apply_changes_hashes_so_dry_run_check_is_meaningful(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        before = digests(r)
        m.apply(r, m.make_plan(r))
        self.assertNotEqual(digests(r), before)

    def test_index_migration_leaves_source_bytes_unchanged(self):
        src = self.d / "s.db"
        build(src, False)
        before = src.read_bytes()
        im.migrate_index(src, self.d / "st.db")
        self.assertEqual(src.read_bytes(), before)


class MigD02(Base):
    @unittest.expectedFailure
    def test_unknown_future_schema_version_rejected_and_untouched(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        write_rec(r, "REQ-1", "Requirement", [], 99)
        before = digests(r)
        self.reject("unknown_schema_version", m.make_plan, r)
        self.assertEqual(digests(r), before)

    @unittest.expectedFailure
    def test_known_version_accepted(self):
        m = self.need()
        self.assertTrue(m.make_plan(make_fixture(self.d / "p"))["planDigest"])

    def test_index_unknown_layout_rejected(self):
        src = self.d / "o.db"
        build(src, False)
        with closing(sqlite3.connect(src)) as db:
            db.execute("PRAGMA user_version=2")
            db.execute("CREATE TABLE extra(x)")
            db.commit()
        with self.assertRaises(im.MigrationRejected) as c:
            im.migrate_index(src, self.d / "x.db")
        self.assertEqual(c.exception.code, "unknown_variant")
        self.assertFalse((self.d / "x.db").exists())


class MigD03(Base):
    @unittest.expectedFailure
    def test_oracle_publishing_unvalidated_generation_not_mixed(self):
        o = ORACLES["MIG-D03"]
        self.assertEqual(o["input"], {"state": "publishing", "newGenerationValidated": False})
        self.assertEqual(o["expected"]["mixedGenerationPublished"], False)
        m = self.need()
        r = make_fixture(self.d / "p")
        before = digests(r)
        with self.assertRaises(m.MigrationRejected):
            m.apply(r, m.make_plan(r), stop_after="publishing")
        j = m.recover(r)
        self.assertIn(j["state"], ("rolled_back", "committed"))
        self.assertEqual(len(versions(r)), 1)
        if j["state"] == "rolled_back":
            self.assertEqual(digests(r), before)

    @unittest.expectedFailure
    def test_fault_completed_run_has_single_generation(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        self.assertEqual(m.apply(r, m.make_plan(r))["state"], "committed")
        self.assertEqual(len(versions(r)), 1)

    def test_index_interrupt_publishes_nothing(self):
        src = self.d / "s.db"
        build(src, False)
        with self.assertRaises(im.MigrationRejected):
            im.migrate_index(src, self.d / "st.db", _interrupt_after="record")
        self.assertFalse((self.d / "st.db").exists())
        im.migrate_index(src, self.d / "st.db")
        self.assertTrue((self.d / "st.db").exists())


class MigD04(Base):
    @unittest.expectedFailure
    def test_ids_refs_history_preserved(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        m.apply(r, m.make_plan(r))
        recs = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (r / "records").glob("*.json")}
        self.assertEqual(sorted(recs), ["REQ-1", "TC-1"])
        self.assertEqual(recs["TC-1"]["refs"], ["REQ-1"])
        self.assertEqual(recs["TC-1"]["id"], "TC-1")
        self.assertTrue((r / "history.jsonl").read_text(encoding="utf-8").startswith(
            '{"seq":1,"event":"approved","id":"A-1"}\n'))
        self.assertTrue((r / "approvals" / "A-1.json").exists())

    @unittest.expectedFailure
    def test_fault_dangling_reference_blocks_migration(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        write_rec(r, "TC-1", "TestCase", ["MISSING"])
        before = digests(r)
        with self.assertRaises(m.MigrationRejected):
            m.apply(r, m.make_plan(r))
        self.assertEqual(digests(r), before)

    def test_index_rows_preserved(self):
        src = self.d / "s.db"
        build(src, False)
        im.migrate_index(src, self.d / "st.db")
        with closing(sqlite3.connect(self.d / "st.db")) as db:
            self.assertEqual(db.execute("SELECT entity_id FROM record ORDER BY 1").fetchall(), [("OP",), ("R",)])


class MigD05(Base):
    @unittest.expectedFailure
    def test_semantic_change_marks_approval_needs_rereview_and_keeps_old(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        old = (r / "approvals" / "A-1.json").read_bytes()
        plan = m.make_plan(r)
        self.assertTrue(any(d.get("code") == "needs_rereview" for d in plan["diagnostics"]))
        m.apply(r, plan)
        self.assertEqual((r / "approvals" / "A-1.json").read_bytes(), old)
        self.assertIn("needs_rereview", (r / "history.jsonl").read_text(encoding="utf-8"))

    @unittest.expectedFailure
    def test_fault_unchanged_meaning_needs_no_rereview(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        (r / "approvals" / "A-1.json").unlink()
        m.apply(r, m.make_plan(r))
        self.assertNotIn("needs_rereview", (r / "history.jsonl").read_text(encoding="utf-8"))


class MigD06(Base):
    @unittest.expectedFailure
    def test_rerun_same_plan_is_idempotent(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        plan = m.make_plan(r)
        m.apply(r, plan)
        once = digests(r)
        m.apply(r, plan)
        self.assertEqual(digests(r), once)

    @unittest.expectedFailure
    def test_fault_modified_plan_digest_rejected(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        plan = dict(m.make_plan(r), planDigest="0" * 64)
        before = digests(r)
        self.reject("plan_digest_mismatch", m.apply, r, plan)
        self.assertEqual(digests(r), before)


class MigD07(Base):
    @unittest.expectedFailure
    def test_corrupt_derived_index_rebuilt_without_touching_canon(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        m.apply(r, m.make_plan(r))
        before = canon(r)
        Path(m.rebuild_index(r)).write_bytes(b"garbage" * 100)
        idx = Path(m.rebuild_index(r))
        with closing(sqlite3.connect(idx)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
        self.assertEqual(canon(r), before)

    @unittest.expectedFailure
    def test_fault_corrupt_canon_not_silently_rebuilt(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        (r / "records" / "REQ-1.json").write_text("{broken", encoding="utf-8")
        with self.assertRaises(m.MigrationRejected):
            m.rebuild_index(r)


class Sys94(Base):
    @unittest.expectedFailure
    def test_sys_94_01_old_fixture_migrates_interrupt_rerun(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        plan = m.make_plan(r)
        with self.assertRaises(m.MigrationRejected):
            m.apply(r, plan, stop_after="staged")
        m.recover(r)
        self.assertEqual(m.apply(r, plan)["state"], "committed")
        self.assertEqual(m.apply(r, plan)["state"], "committed")

    @unittest.expectedFailure
    def test_sys_94_01_fault_unknown_newer_version_rejected(self):
        MigD02.test_unknown_future_schema_version_rejected_and_untouched(self)

    @unittest.expectedFailure
    def test_sys_94_02_mixed_snapshot_rejected(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        write_rec(r, "REQ-1", "Requirement", [], snapshotId="S2")
        write_rec(r, "TC-1", "TestCase", ["REQ-1"], snapshotId="S1")
        self.reject("snapshot_mismatch", m.make_plan, r)

    @unittest.expectedFailure
    def test_sys_94_02_same_snapshot_accepted(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        write_rec(r, "REQ-1", "Requirement", [], snapshotId="S1")
        write_rec(r, "TC-1", "TestCase", ["REQ-1"], snapshotId="S1")
        self.assertTrue(m.make_plan(r)["planDigest"])

    @unittest.expectedFailure
    def test_sys_94_03_failure_protects_canon_and_is_explicit(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        before = canon(r)
        with self.assertRaises(m.MigrationRejected) as c:
            m.apply(r, m.make_plan(r), stop_after="validated")
        self.assertTrue(c.exception.code)
        m.recover(r)
        self.assertEqual(canon(r), before)

    @unittest.expectedFailure
    def test_sys_94_03_fault_rejected_run_not_reported_committed(self):
        m = self.need()
        r = make_fixture(self.d / "p")
        try:
            j = m.apply(r, m.make_plan(r), stop_after="staged")
        except m.MigrationRejected:
            return
        self.assertNotEqual(j["state"], "committed")

    def test_sys_94_04_oracles_present_and_contract_not_an_execution_record(self):
        ids = {f"MIG-D0{i}" for i in range(1, 8)}
        self.assertEqual(ids, {c["id"] for c in CASES if c["id"].startswith("MIG-D")})
        self.assertIn("MIG-D03", ORACLES)
        for c in CASES:
            if c["id"] in ids:
                self.assertEqual(c["status"], "not_run")

    @unittest.expectedFailure
    def test_sys_94_04_fault_execution_evidence_store_missing(self):
        self.need()
        self.fail("no execution-evidence store for migration runs yet; unexecuted must not pass")


if __name__ == "__main__":
    unittest.main(verbosity=1)
