import json
from pathlib import Path
import tempfile
import sqlite3
import unittest
from unittest.mock import patch

import coverage_workbench as coverage
import human_review_store as reviews
from reference_workbench import scope_binding


class HumanReviewStoreTest(unittest.TestCase):
    def test_decision_history_is_target_bound_and_paged(self):
        scope = dict(coverageScopeId='s', snapshotId='snap', profileId='p', generation=1, documents=[])
        binding = scope_binding(scope)
        src, db = sqlite3.connect(':memory:'), sqlite3.connect(':memory:')
        src.execute('CREATE TABLE members(binding,snapshot,id)')
        src.execute('INSERT INTO members VALUES(?,?,?)', (binding, 'm', 'T'))
        db.execute('CREATE TABLE decisions(binding,metric,member,version,body)')
        member = reviews.digest([binding, 'm', 'T', 'policy'])
        for v in (1, 2, 3):
            db.execute('INSERT INTO decisions VALUES(?,?,?,?,?)',
                       (binding, 'm', member, v, json.dumps(dict(record=dict(decision='REOPEN', actor='human')))))
        with patch.object(reviews, 'policy', return_value=({}, 'policy')), \
             patch.object(reviews.dashboard, 'selected', return_value=({'status': 'PUBLISHED'}, True)), \
             patch.object(reviews.dashboard, 'readonly', return_value=src), patch.object(reviews, 'store', return_value=db):
            page = reviews.decision_history('unused', scope, 'm', 'T', limit=2)
        self.assertEqual([r['version'] for r in page['items']], [3, 2])
        self.assertEqual(page['nextBefore'], 2)

    def test_summary_batches_latest_decisions_across_boundary(self):
        scope = dict(coverageScopeId="s", snapshotId="snap", profileId="p", generation=1,
                     documents=[dict(sourceId="doc")])
        binding = scope_binding(scope)
        src, db = sqlite3.connect(":memory:"), sqlite3.connect(":memory:")
        src.execute("CREATE TABLE members(binding,snapshot,id)")
        src.executemany("INSERT INTO members VALUES (?,?,?)", [(binding, "m", str(i)) for i in range(405)])
        db.execute("CREATE TABLE decisions(binding,metric,member,version,body)")
        def add(target, version, state, decision):
            oid = reviews.digest([binding, "m", target, "policy"])
            db.execute("INSERT INTO decisions VALUES (?,?,?,?,?)", (binding, "m", oid, version,
                       json.dumps(dict(state=state, record=dict(decision=decision)))))
        add("0", 1, "APPROVED", "APPROVE")
        add("0", 2, "REOPENED", "REOPEN")
        add("404", 1, "APPROVED", "APPROVE")
        db.commit()
        with patch.object(reviews, "policy", return_value=({}, "policy")), \
             patch.object(reviews.dashboard, "selected", return_value=({"status": "PUBLISHED", "state": "FIXED"}, True)), \
             patch.object(reviews.dashboard, "readonly", return_value=src), patch.object(reviews, "store", return_value=db):
            result = reviews.review_summary("unused", scope, "m")
        self.assertEqual((result["expected"], result["valid"], result["approved"]), (405, 1, 1))
        self.assertEqual(result["states"], {"PENDING": 403, "REOPENED": 1, "APPROVED": 1})

    def test_sparse_ranked_pages_match_full_sort_on_readonly_database(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "metrics.sqlite"
            db = sqlite3.connect(path)
            db.execute("""CREATE TABLE members(binding,snapshot,id,ordinal,refs,processed,defined,
                       approved,reachable,passed,decided,executed,PRIMARY KEY(binding,snapshot,id))""")
            db.execute("CREATE INDEX member_order ON members(binding,snapshot,ordinal)")
            db.executemany("INSERT INTO members VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           [("b", "s", str(i), i, "[]", 0, 0, 0, 0, 0, 0, 0) for i in range(80)])
            db.commit()
            db.close()
            configs = {"2": {"due": "2026-01-01T00:00:00Z"}, "7": {"severity": "P0"},
                       "30": {"severity": "P2"}, "50": {"dependencies": ["x"]},
                       "99": {"severity": "P0"}, "12": {}}
            ranks = reviews.queue_ranks(configs)
            db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
            try:
                expected = sorted(range(80), key=lambda i: (ranks.get(str(i), reviews.DEFAULT_QUEUE_RANK), i))
                for offset in range(0, 90, 7):
                    rows = reviews.review_page_rows(db, "b", "s", ranks, offset, 7)
                    self.assertEqual([int(row[0]) for row in rows], expected[offset:offset + 7])
                self.assertEqual([int(row[0]) for row in reviews.review_page_rows(db, "b", "s", {}, 2, 3)],
                                 [2, 3, 4])
            finally:
                db.close()

    def test_dependency_order_and_unresolved(self):
        scope = dict(coverageScopeId="s", snapshotId="snap", profileId="p", generation=1, documents=[])
        binding = scope_binding(scope)
        src, db = sqlite3.connect(":memory:"), sqlite3.connect(":memory:")
        try:
            src.execute("CREATE TABLE members(binding,snapshot,id)")
            src.execute("INSERT INTO members VALUES (?,?,?)", (binding, "m", "T"))
            db.execute("CREATE TABLE decisions(binding,metric,member,version,body)")
            cfg = {"U": {"severity": "P0", "dependencies": ["T", "missing"]}, "T": {"severity": "P2"}}
            pol = {"reviewQueue": {binding: {"m": cfg}}}
            q = reviews.dependencies(scope, "m", "U", pol, "pd", src, db)
            self.assertTrue(q["blocked"])
            self.assertEqual([d["state"] for d in q["dependencies"]], ["PENDING", "UNRESOLVED"])
            ranks = reviews.queue_ranks(cfg)
            self.assertLess(ranks["U"], ranks["T"])
        finally:
            src.close()
            db.close()

    def test_bulk_is_bound_and_atomic(self):
        scope = dict(coverageScopeId="s", snapshotId="snap", profileId="p", generation=1,
                     documents=[dict(sourceId="doc")])
        binding = scope_binding(scope)
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / ".sael"
            (folder / "coverage").mkdir(parents=True)
            attrs = {k: "same" for k in reviews.review.GROUP_KEY}
            attrs.update(scope=binding, targetRevision="m", policyRevision="1", reviewKind="REV-H002", severity="P2",
                         equivalence="proven", evidenceRefs=["reviewed-source"])
            policy = dict(revision="1", actors={"alice": ["OWNER"]}, targetAuthors={"T": "a", "U": "b"},
                          families={"COV-004": dict(kind="REV-H002", roles=["OWNER"], evidence=["SOURCE_REFS"])},
                          gateBindings={binding: {"GATE-014": dict(metric="m", family="COV-004")}},
                          bulkTargets={binding: {"m": {"T": attrs, "U": attrs}}})
            (folder / "human-review-policy.json").write_text(json.dumps(policy), encoding="utf-8")
            db = coverage.open_db(root)
            db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (binding, "m", "COV-004", "PROCESSED", "{}", "token", "FIXED", "PUBLISHED",
                        2, "1", "[]", "{}", 1))
            for n, target in enumerate(("T", "U")):
                db.execute("INSERT INTO members VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (binding, "m", target, n, 1, 1, 0, 0, 0, 0, '["ref"]', "{}", 0, 0))
            db.close()
            members = [dict(target=t, version=0) for t in ("T", "U")]
            with patch.object(reviews.dashboard, "selected", return_value=(dict(status="PUBLISHED", state="FIXED", family="COV-004"), True)):
                sample = reviews.audit_sample_create(root, scope, "m", "alice", 2, "seed-1")
                self.assertEqual(sample["id"], reviews.audit_sample_create(root, scope, "m", "alice", 2, "seed-1")["id"])
                self.assertEqual(sample["approvedByAudit"], [])
                self.assertEqual([r["state"] for r in reviews.audit_sample_read(root, scope, "m", sample["id"])["results"]],
                                 ["PENDING", "PENDING"])
                with self.assertRaises(ValueError):
                    reviews.audit_sample_create(root, scope, "m", "AI", 1, "seed")
                with self.assertRaises(ValueError):
                    reviews.audit_sample_create(root, scope, "m", "alice", 3, "seed")
                self.assertEqual(reviews.read_page(root, scope, "m", target="T")["items"][0]["target"], "T")
                candidates = reviews.read_page(root, scope, "m")["items"]
                self.assertTrue(all(r["bulk"]["eligible"] for r in candidates))
                self.assertEqual(candidates[0]["bulk"]["group"], candidates[1]["bulk"]["group"])
                p = reviews.bulk_approve(root, scope, "m", members, "alice", "checked", "batch")
                with self.assertRaises(ValueError):
                    reviews.bulk_approve(root, scope, "m", members, "alice", "checked", "batch",
                                         p["previewDigest"], True, ["T"], True)
                for targets, confirmation in [(["T", "U"], "false"), (["T", "U", "U"], True),
                                               ("TU", True), (["T", {}], True)]:
                    with self.assertRaises(ValueError):
                        reviews.bulk_approve(root, scope, "m", members, "alice", "checked", "batch",
                                             p["previewDigest"], True, targets, confirmation)
                result = reviews.bulk_approve(root, scope, "m", members, "alice", "checked", "batch",
                                              p["previewDigest"], True, ["T", "U"], True)
                self.assertTrue(result["applied"])
                receipt = reviews.bulk_decision_receipt(root, scope, "m", members, "alice", "checked",
                                                        "batch", p["previewDigest"])
                self.assertTrue(receipt["found"])
                self.assertEqual(receipt["targets"], ["T", "U"])
                with self.assertRaises(ValueError):
                    reviews.bulk_decision_receipt(root, scope, "m", members, "bob", "checked",
                                                  "batch", p["previewDigest"])
                self.assertEqual([r["state"] for r in reviews.audit_sample_read(root, scope, "m", sample["id"])["results"]],
                                 ["APPROVED", "APPROVED"])
                single = reviews.audit_sample_create(root, scope, "m", "alice", 1, "seed-1")
                selected = single["sample"][0]
                other = next(t for t in ("T", "U") if t != selected)
                with self.assertRaises(ValueError):
                    reviews.audit_sample_check(root, scope, "m", single["id"], other, 1, "alice")
                with self.assertRaises(ValueError):
                    reviews.audit_sample_check(root, scope, "m", single["id"], selected, 0, "alice")
                reviews.audit_sample_check(root, scope, "m", single["id"], selected, 1, "alice")
                self.assertTrue(reviews.audit_sample_read(root, scope, "m", single["id"])["results"][0]["checked"])
                self.assertFalse(reviews.audit_sample_read(root, scope, "m", sample["id"])["results"][0]["checked"])
                summary = reviews.review_summary(root, scope, "m")
                self.assertEqual((summary["expected"], summary["valid"], summary["approved"],
                                  summary["excluded"], summary["remaining"]), (2, 2, 2, 0, 0))
                self.assertEqual(summary["approvalRate"], 1)
                self.assertEqual([r["version"] for r in reviews.read_page(root, scope, "m")["items"]], [1, 1])
                self.assertTrue(all(not r["bulk"]["eligible"] for r in reviews.read_page(root, scope, "m")["items"]))
                gate = reviews.gate_input(root, scope, "m", "GATE-014")
                self.assertEqual(gate["approved"], ["T", "U"])
                with self.assertRaises(ValueError):
                    reviews.gate_input(root, scope, "m", "GATE-030")

    def test_preview_commit_roles_and_replay(self):
        scope = dict(coverageScopeId="s", snapshotId="snap", profileId="p", generation=1,
                     documents=[dict(sourceId="doc")])
        binding = scope_binding(scope)
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / ".sael"
            (folder / "coverage").mkdir(parents=True)
            (folder / "human-review-policy.json").write_text(json.dumps(dict(revision="1",
                actors={"alice": ["OWNER"], "bob": ["OWNER"]}, targetAuthors={"T": "author"},
                families={"COV-004": dict(kind="REV-H002", roles=["OWNER"], evidence=["SOURCE_REFS"],
                                         decisions=2)})), encoding="utf-8")
            db = coverage.open_db(root)
            db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (binding, "m", "COV-004", "PROCESSED", "{}", "token", "FIXED", "PUBLISHED",
                        1, "1", "[]", "{}", 1))
            db.execute("INSERT INTO members VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (binding, "m", "T", 0, 1, 1, 0, 0, 0, 0, '["ref"]', "{}", 0, 0))
            db.close()
            with patch.object(reviews.dashboard, "selected", return_value=(dict(status="PUBLISHED", state="FIXED", family="COV-004"), True)):
                with self.assertRaises(ValueError):
                    reviews.decide(root, scope, "m", "T", "alice", "DEFER", "waiting", 0, "defer")
                defer = reviews.decide(root, scope, "m", "T", "alice", "DEFER", "waiting", 0, "defer",
                                       due="2027-01-01", owner="bob")
                with self.assertRaises(ValueError):
                    reviews.decide(root, scope, "m", "T", "alice", "DEFER", "waiting", 0, "defer",
                                   defer["previewDigest"], True, due="2027-01-02", owner="bob")
                p = reviews.decide(root, scope, "m", "T", "alice", "APPROVE", "checked", 0, "a")
                self.assertEqual(p["state"], "DECISION_PROPOSED")
                self.assertEqual(reviews.read_page(root, scope, "m")["items"][0]["version"], 0)
                reviews.decide(root, scope, "m", "T", "alice", "APPROVE", "checked", 0, "a", p["previewDigest"], True)
                p = reviews.decide(root, scope, "m", "T", "bob", "APPROVE", "checked", 1, "b")
                result = reviews.decide(root, scope, "m", "T", "bob", "APPROVE", "checked", 1, "b", p["previewDigest"], True)
                receipt = reviews.decision_receipt(root, scope, "m", "T", "b", p["previewDigest"])
                self.assertTrue(receipt["found"])
                self.assertEqual(receipt["version"], result["version"])
                self.assertFalse(reviews.decision_receipt(root, scope, "m", "other", "b", p["previewDigest"])["found"])
                with self.assertRaises(ValueError):
                    reviews.decision_receipt(root, scope, "m", "T", "b", "0" * 64)
                self.assertEqual(result["state"], "APPROVED")
                with self.assertRaises(ValueError):
                    reviews.decide(root, scope, "m", "T", "unknown", "APPROVE", "x", 2, "c")
                p = reviews.decide(root, scope, "m", "T", "alice", "REOPEN", "recheck", 2, "reopen")
                reviews.decide(root, scope, "m", "T", "alice", "REOPEN", "recheck", 2, "reopen", p["previewDigest"], True)
                p = reviews.decide(root, scope, "m", "T", "alice", "DEFER", "waiting", 3, "defer",
                                   due="2020-01-01", owner="bob")
                reviews.decide(root, scope, "m", "T", "alice", "DEFER", "waiting", 3, "defer",
                               p["previewDigest"], True, due="2020-01-01", owner="bob")
                summary = reviews.review_summary(root, scope, "m")
                self.assertEqual((summary["expected"], summary["valid"], summary["approved"],
                                  summary["remaining"]), (1, 1, 0, 1))
                self.assertEqual(summary["states"], {"DEFERRED": 1})
                followup = reviews.read_page(root, scope, "m")["items"][0]["followup"]
                self.assertEqual(followup, dict(due="2020-01-01", owner="bob", overdue=True))
