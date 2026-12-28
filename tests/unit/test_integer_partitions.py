import sys
import copy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import integer_partitions as ip
import model_loader
import partition_drafts
import partition_space
import partition_frontier
import plan_assessments
from plan_assessments import Conflict


class PartitionTests(unittest.TestCase):
    def test_preview_checks_only_target_anchors_without_scanning_snapshot(self):
        class MembershipOnly:
            def __contains__(self, anchor):
                return anchor == "A1"

            def __iter__(self):
                raise AssertionError("The full snapshot must not be traversed")

        req = dict(kind="Requirement", verificationScope="leaf", lifecycle="active",
                   applicability=dict(profiles=["P"]), acceptance=[dict(id="AC")], sourceAnchors=["A1", "A2"])
        model = SimpleNamespace(snapshot_id="S", profile="P", records={"R": req}, resolved=MembershipOnly())
        body = dict(snapshotId="S", requirementId="R", acceptanceId="AC", viewpoint="BND",
                    sourceAnchorRefs=["A1"], axis="occupancy", lower="0", upper="8", comparisons=[], boundaries=[])
        self.assertEqual(ip.preview(model, body)["axis"], "occupancy")
        with self.assertRaises(ValueError):
            ip.preview(model, dict(body, sourceAnchorRefs=["A2"]))

    def make(self, **overrides):
        args = dict(axis="occupancy", lower="0", upper="8", comparisons=[
            dict(operator="<", constant="4"), dict(operator="==", constant="8")],
            boundaries=["0", "1", "7", "8"], context={"profile": "p"})
        return ip.propose(**dict(args, **overrides))

    def test_fifo_and_duplicate_boundaries(self):
        result = self.make()
        self.assertEqual([(p["lower"], p["upper"]) for p in result["partitions"]],
                         [("0", "0"), ("1", "1"), ("2", "3"), ("4", "6"), ("7", "7"), ("8", "8")])
        self.assertEqual(result["domainSize"], "9")
        self.assertEqual(result, self.make())
        self.assertNotEqual(result["scopeDigest"], self.make(context={"profile": "q"})["scopeDigest"])

    def test_comparison_truth_is_constant_in_each_interval(self):
        ops = {"<": lambda a,b: a < b, "<=": lambda a,b: a <= b, ">": lambda a,b: a > b,
               ">=": lambda a,b: a >= b, "==": lambda a,b: a == b, "!=": lambda a,b: a != b}
        for op, fn in ops.items():
            for cut in range(-4, 5):
                result = self.make(lower="-2", upper="2", boundaries=[],
                                   comparisons=[dict(operator=op, constant=str(cut))])
                values = []
                for part in result["partitions"]:
                    interval = list(range(int(part["lower"]), int(part["upper"]) + 1))
                    self.assertEqual(len({fn(x, cut) for x in interval}), 1)
                    values.extend(interval)
                self.assertEqual(values, list(range(-2, 3)))

    def test_large_integers_and_invalid_input(self):
        high = "9" * 200
        self.assertEqual(self.make(upper=high, comparisons=[], boundaries=[])["partitions"][-1]["upper"], high)
        for overrides in (dict(lower="9"), dict(upper="01"), dict(lower="-0"),
                          dict(comparisons=[dict(operator="&", constant="1")])):
            with self.assertRaises(ValueError):
                self.make(**overrides)

    def test_preview_requires_current_resolved_spec_evidence(self):
        model = model_loader.load(ROOT / "examples" / "sync_fifo")
        req = next(r for r in model.by_kind["Requirement"] if r["verificationScope"] == "leaf"
                   and model.profile in r["applicability"]["profiles"] and r["acceptance"]
                   and any(a in model.resolved for a in r["sourceAnchors"]))
        body = dict(snapshotId=model.snapshot_id, requirementId=req["id"], acceptanceId=req["acceptance"][0]["id"],
                    viewpoint="BND", sourceAnchorRefs=[next(a for a in req["sourceAnchors"] if a in model.resolved)],
                    axis="occupancy", lower="0", upper="8", comparisons=[], boundaries=["0", "8"])
        self.assertEqual(len(ip.preview(model, body)["partitions"]), 5)
        for change in (dict(snapshotId="old"), dict(sourceAnchorRefs=[]), dict(sourceAnchorRefs=["UNKNOWN"])):
            with self.assertRaises(ValueError):
                ip.preview(model, dict(body, **change))
        with tempfile.TemporaryDirectory() as root:
            local = copy.copy(model)
            local.root = Path(root)
            resolved = model.resolved
            class MembershipOnly:
                def __contains__(self, anchor):
                    return anchor in resolved
                def __iter__(self):
                    raise AssertionError("The full snapshot must not be traversed")
            local.resolved = MembershipOnly()
            assessment = plan_assessments.submit(local, dict(snapshotId=local.snapshot_id,
                requirementId=body["requirementId"], acceptanceId=body["acceptanceId"], viewpoint="BND",
                revision=0, action="draft", decision="applicable", actor="engineer", reason="Check scope",
                sourceAnchorRefs=body["sourceAnchorRefs"]))
            self.assertEqual(assessment["status"], "draft")
            request = dict(proposal=body, scopeDigest=ip.preview(local, body)["scopeDigest"],
                           actor="engineer", reason="FIFO boundaries")
            first = partition_drafts.save(local, request)
            self.assertEqual(partition_drafts.save(local, request), first)
            self.assertEqual(partition_drafts.list_drafts(local, body["requirementId"], body["acceptanceId"], "BND"),
                             [first])
            with self.assertRaises(ValueError):
                partition_drafts.save(local, dict(request, scopeDigest="wrong"))
            review = dict(snapshotId=local.snapshot_id, requirementId=body["requirementId"],
                          acceptanceId=body["acceptanceId"], viewpoint="BND", scopeDigest=request["scopeDigest"],
                          actor="engineer", reason="Checked boundaries", decision="approved")
            with self.assertRaises(ValueError):
                partition_drafts.review(local, review)
            reviewed = partition_drafts.review(local, dict(review, actor="reviewer"))
            self.assertEqual(reviewed["status"], "approved")
            self.assertEqual(partition_drafts.list_drafts(local, body["requirementId"], body["acceptanceId"], "BND"),
                             [reviewed])
            with self.assertRaises(Conflict):
                partition_drafts.review(local, dict(review, actor="another"))
            with self.assertRaises(Conflict):
                partition_drafts.review(local, dict(review, actor="another", snapshotId="old"))
            second = dict(body, axis="read_enable", upper="1", boundaries=["0", "1"])
            second_digest = ip.preview(local, second)["scopeDigest"]
            partition_drafts.save(local, dict(request, proposal=second, scopeDigest=second_digest))
            query = dict(snapshotId=local.snapshot_id, requirementId=body["requirementId"],
                         acceptanceId=body["acceptanceId"], viewpoint="BND",
                         scopeDigests=[request["scopeDigest"], second_digest], start="0", limit=2)
            with self.assertRaises(ValueError):
                partition_space.page(local, query)
            partition_drafts.review(local, dict(review, actor="reviewer", scopeDigest=second_digest))
            first_page = partition_space.page(local, query)
            last_page = partition_space.page(local, dict(query, start=first_page["next"], limit=100))
            self.assertEqual(first_page["total"], "10")
            self.assertEqual(len(first_page["rows"]) + len(last_page["rows"]), 10)
            self.assertIsNone(last_page["next"])
            self.assertEqual(first_page["scopeDigest"], last_page["scopeDigest"])
            with self.assertRaises(ValueError):
                partition_space.page(local, dict(query, start="11"))
            context = {k: v for k, v in query.items() if k not in ("start", "limit")}
            opened = partition_frontier.update(local, dict(context, action="open", budget="3"))
            self.assertEqual(opened["next"], "0")
            advance = dict(context, action="advance", budget="3", expectedNext="0", limit=2)
            self.assertEqual(partition_frontier.update(local, advance)["next"], "2")
            with self.assertRaises(Conflict):
                partition_frontier.update(local, advance)
            with self.assertRaises(RuntimeError):
                partition_frontier.update(local, dict(advance, expectedNext="2", budget="6"), fail_after_items=True)
            paused = partition_frontier.update(local, dict(advance, expectedNext="2"))
            self.assertEqual((paused["next"], paused["state"]), ("3", "budget_stopped"))
            finished = partition_frontier.update(local, dict(advance, expectedNext="3", budget="10", limit=10))
            self.assertTrue(finished["enumerationComplete"])
            self.assertFalse(finished["evaluationComplete"])
            from unittest.mock import patch
            statements = []
            connect = partition_frontier.sqlite3.connect
            def traced_connect(*args, **kwargs):
                db = connect(*args, **kwargs)
                db.set_trace_callback(statements.append)
                return db
            with patch.object(partition_frontier.sqlite3, "connect", side_effect=traced_connect):
                queue = partition_frontier.targets(local, finished["scopeDigest"], "0", 2)
            self.assertEqual(sum("FROM target" in sql for sql in statements), 1)
            self.assertIn("BEGIN", statements)

            self.assertEqual(queue["next"], "2")
            self.assertEqual([r["state"] for r in queue["rows"]], ["queued", "queued"])
            self.assertEqual(len({r["targetKey"] for r in queue["rows"]}), 2)
            self.assertIsNone(partition_frontier.targets(local, finished["scopeDigest"], "2", 100)["next"])
            assessment = dict(snapshotId=local.snapshot_id, scopeDigest=finished["scopeDigest"], ordinal="0",
                              revision=0, action="propose", actor="engineer", reason="Read is inhibited",
                              expected="Read pointer remains unchanged", sourceAnchorRefs=body["sourceAnchorRefs"])
            with self.assertRaises(ValueError):
                partition_frontier.assess(local, dict(assessment, sourceAnchorRefs=["UNKNOWN"]))
            candidate = partition_frontier.assess(local, assessment)
            self.assertEqual(candidate["state"], "proposed")
            with self.assertRaises(Conflict):
                partition_frontier.assess(local, assessment)
            review = {k: v for k, v in assessment.items() if k not in ("expected", "sourceAnchorRefs")}
            review.update(action="review", revision=1, decision="approved")
            with self.assertRaises(ValueError):
                partition_frontier.assess(local, review)
            approved = partition_frontier.assess(local, dict(review, actor="reviewer"))
            self.assertEqual(approved["state"], "approved")
            summary = partition_frontier.targets(local, finished["scopeDigest"], "0", 1)
            self.assertEqual(summary["rows"][0]["revision"], 2)
            mixed = partition_frontier.targets(local, finished["scopeDigest"], "0", 3)["rows"]
            self.assertEqual([(r["state"], r["revision"]) for r in mixed],
                             [("approved", 2), ("queued", 0), ("queued", 0)])
            self.assertEqual(mixed[0]["assessment"]["reviewer"], "reviewer")

            self.assertEqual((summary["counts"]["approved"], summary["counts"]["queued"]), (1, 9))
            self.assertFalse(summary["evaluationComplete"])
            self.assertFalse(summary["reviewComplete"])
            self.assertEqual(partition_frontier.targets(local, finished["scopeDigest"], "1", 1)["rows"][0]["state"], "queued")
            for ordinal in range(1, 10):
                partition_frontier.assess(local, dict(assessment, ordinal=str(ordinal)))
            summary = partition_frontier.targets(local, finished["scopeDigest"], "0", 1)
            self.assertTrue(summary["evaluationComplete"])
            self.assertFalse(summary["reviewComplete"])
            for ordinal in range(1, 10):
                partition_frontier.assess(local, dict(review, ordinal=str(ordinal), actor="reviewer"))
            self.assertTrue(partition_frontier.targets(local, finished["scopeDigest"], "0", 1)["reviewComplete"])
