import tests  # checkout bootstrap
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sael.verification import implementation_coverage_projection as projection


class ProjectionTest(unittest.TestCase):
    def test_roles_from_different_checkpoints_do_not_complete_each_other(self):
        missing = projection.missing_checkpoint_roles(
            ["a", "b"], {"DRIVER", "MONITOR"}, {"a": {"DRIVER"}, "b": {"MONITOR"}})
        self.assertEqual(missing, {"a": ["MONITOR"], "b": ["DRIVER"]})
        self.assertEqual(projection.missing_checkpoint_roles(
            ["a"], {"DRIVER"}, {"a": {"DRIVER"}}), {})

    def test_filter_before_pagination(self):
        with tempfile.TemporaryDirectory() as root:
            model = SimpleNamespace(root=root, profile="p", snapshot_id="s", records={
                "vp": dict(kind="VerificationPattern", profiles=["p"],
                           expected=[dict(id="cp", obligationRefs=[str(i) for i in range(52)])])})
            def page(view, offset=0):
                return projection.project(model, {}, "vp", "temporal", offset, view=view)
            row = page("all")["items"][0]
            saved = {row["obligationId"]: dict(version=1, decision="EXCLUDE", basis=row["basis"])}
            with patch("sael.verification.implementation_approval_store.decisions", return_value=saved):
                first = page("remaining")
                self.assertEqual((first["denominator"], first["filteredCount"], first["next"]), (52, 51, 50))
                self.assertNotIn(row["obligationId"], [r["obligationId"] for r in first["items"]])
                self.assertEqual(len(page("remaining", 50)["items"]), 1)
                self.assertEqual(page("missing")["filteredCount"], 52)
                self.assertEqual(page("pending")["filteredCount"], 0)
                with self.assertRaises(ValueError):
                    page("bad")

    def test_reverse_lookup_reuses_all_matching_checkpoints(self):
        from sael.verification.verification_source_inventory import InventoryIndex
        with tempfile.TemporaryDirectory() as root:
            pattern = dict(kind="VerificationPattern", profiles=["p"], expected=[
                dict(id="x", obligationRefs=["a", "b"]), dict(id="y", obligationRefs=["a"])])
            model = SimpleNamespace(root=root, profile="p", snapshot_id="s", records={"vp": pattern})
            index = InventoryIndex({"vp": []})
            first = projection.project(model, index, "vp", "temporal", target="a")
            self.assertEqual(first["items"][0]["checkpoints"], ["x", "y"])
            cached = index.lookup(model, "vp")
            second = projection.project(model, index, "vp", "temporal", target="b")
            self.assertEqual(second["items"][0]["checkpoints"], ["x"])
            self.assertIs(cached[0], index.lookup(model, "vp")[0])

    def test_current_confirmations_only(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / ".sael-workbench"
            path.mkdir()
            with closing(sqlite3.connect(path / "verification-semantic.sqlite3")) as db:
                db.execute("CREATE TABLE judgment(trace TEXT,aspect TEXT,version INTEGER,body TEXT)")
                for tid in ("current", "stale"):
                    for aspect in projection.ROLE_ASPECTS["ASSERTION"]:
                        body = dict(snapshotId="s" if tid == "current" else "old",
                                    profileId="p", traceDigest=tid, state="MATCH")
                        db.execute("INSERT INTO judgment VALUES (?,?,?,?)", (tid, aspect, 1, json.dumps(body)))
                db.commit()
            records = {"vp": dict(kind="VerificationPattern", profiles=["p"],
                                  expected=[dict(id="cp", expected="rd_accept=0", obligationRefs=["a", "b"])]),
                       **{tid: dict(role="ASSERTION", **{"from": dict(fieldId="cp")})
                          for tid in ("current", "stale")}}
            model = SimpleNamespace(root=root, profile="p", snapshot_id="s", records=records)
            def ctx(model, tid):
                return dict(snapshotId="s", profileId="p", traceDigest=tid,
                            eligible=True, reviewState="approved")
            with patch.object(projection, "context", side_effect=ctx):
                result = projection.project(model, {"vp": ["stale", "current"]}, "vp", "temporal")
            self.assertEqual(result["implemented"], 2)
            records["vp"]["expected"][0]["expected"] = " TBD "
            unresolved = projection.project(model, {"vp": ["current"]}, "vp", "temporal")
            self.assertEqual((unresolved["implemented"], unresolved["denominator"]), (0, 2))
            records["vp"]["expected"][0]["expected"] = "rd_accept=0"
            self.assertEqual(result["approved"], 0)
            records["vp"]["expected"].append(dict(id="other", obligationRefs=["c"]))
            records["stale"]["from"]["fieldId"] = "other"
            with patch.object(projection, "context", side_effect=ctx) as lookup:
                selected = projection.project(model, {"vp": ["stale", "current"]}, "vp", "temporal", target="a")
                lookup.assert_called_once_with(model, "current")
            # The fixture changed above; compare against the current full projection.
            with patch.object(projection, "context", side_effect=ctx):
                current = projection.project(model, {"vp": ["stale", "current"]}, "vp", "temporal")
            self.assertEqual(selected["items"], current["items"][:1])
            with closing(sqlite3.connect(path / "verification-semantic.sqlite3")) as db:
                db.execute("INSERT INTO judgment VALUES (?,?,?,?)", ("current", "reset", 2, '{"state":"MISMATCH"}'))
                db.commit()
            self.assertEqual(projection.project(model, {"vp": ["current"]}, "vp", "temporal")["implemented"], 0)
            records["stale"]["from"]["fieldId"] = "cp"
            with patch.object(projection, "context", side_effect=ctx):
                result = projection.project(model, {"vp": ["stale"]}, "vp", "temporal")
            self.assertEqual(result["implemented"], 0)
            self.assertEqual(result["items"][0]["missingRoles"], ["ASSERTION"])

    def test_independent_decision_and_reopen(self):
        from sael.verification import implementation_approval_store as approval
        with tempfile.TemporaryDirectory() as root:
            model = SimpleNamespace(root=root, profile="p", snapshot_id="s", records={
                "vp": dict(kind="VerificationPattern", profiles=["p"],
                           expected=[dict(id="cp", obligationRefs=["a"])])})
            row = projection.project(model, {}, "vp", "temporal")["items"][0]
            payload = dict(patternId="vp", kind="temporal", obligationId="a", basis=row["basis"],
                           version=0, key="test-key-123456789", decision="APPROVE", reason="review")
            with self.assertRaisesRegex(ValueError, "incomplete"):
                approval.write(model, {}, payload, "reviewer")
            payload["decision"] = "EXCLUDE"
            first = approval.write(model, {}, payload, "reviewer")
            self.assertEqual(approval.write(model, {}, payload, "reviewer"), first)
            self.assertEqual(projection.project(model, {}, "vp", "temporal")["excluded"], 1)
            payload.update(decision="REOPEN", version=1, key="test-key-987654321")
            approval.write(model, {}, payload, "reviewer")
            self.assertEqual(projection.project(model, {}, "vp", "temporal")["remaining"], 1)
            model.snapshot_id = "new"
            self.assertEqual(projection.project(model, {}, "vp", "temporal")["items"][0]["decision"], "STALE")


if __name__ == "__main__":
    unittest.main()

