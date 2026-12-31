"""DEV-015 / REVUI-02,04,05. Run with python tests/test_reviews.py."""
import json
import shutil
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import reviews
from module_index_cache import ModuleIndexCache

TARGET = "TR-RTL-003-B"
REVIEW = "/api/v1/reviews"
PROPOSE = "/api/v1/proposals"


class StaleReviewBasisTest(unittest.TestCase):
    def test_missing_current_review_requires_refreshed_spec_before_approval(self):
        item = dict(kind='Requirement', applicability=dict(profiles=['default']))
        model = SimpleNamespace(records={'REQ': item}, profile='default', reviews={}, target_digest=lambda _: 'D')
        body = dict(targetId='REQ', targetDigest='D', decision='approved', reason='checked')
        for previous in (None, 'REV-OLD'):
            with self.subTest(previous=previous), patch.object(reviews, '_history', return_value=previous), \
                 patch.object(reviews, '_unrefreshed_spec_basis', return_value=True):
                with self.assertRaisesRegex(ValueError, 'Refresh the specification'):
                    reviews._review(model, body)


class LargeAnchorUpgradeTest(unittest.TestCase):
    def test_selective_module_parse_and_reuse(self):
        from sv_adapter import SELECTIVE_INDEX_BYTES
        source = SimpleNamespace(stamp=(0, 0, SELECTIVE_INDEX_BYTES + 1),
                                 byte_offset=Mock(side_effect=[10, 20, 10, 20]))
        model = SimpleNamespace(
            records={"ART-RTL": {"id": "ART-RTL", "artifactKind": "rtl", "path": "rtl/test.sv"}},
            sources={"ART-RTL": source},
            sv_unit_ranges={"ART-RTL": {"fifo": [(0, 30, 1, 1)], "other": [(30, 60, 2, 1)]}},
            sv_unit_lookup={"ART-RTL": ((0, 30), (30, 60))},
            sv_review_unit_lookup={}, sv_module_indexes=ModuleIndexCache())
        span = dict(startLine=1, startColumn=11, endLine=1, endColumn=21)
        anchor = dict(id="ANC-ONE", artifact="ART-RTL", anchorKind="range",
                      locator={"type": "range"}, snapshot={"span": span})
        index = Mock()
        index.nodes = [1]
        index.bind.return_value = {"ANC-ONE": {"type": "sv_ast", "symbol": "fifo"}}
        index.resolve.return_value = {"ANC-ONE": {"status": "resolved", "span": span}}
        with (patch("sv_adapter.parse", side_effect=AssertionError("whole-file parse")),
              patch("sv_adapter.parse_module", return_value=index) as selective):
            first, second = deepcopy(anchor), deepcopy(anchor)
            reviews._upgrade_sv_anchor(model, first)
            reviews._upgrade_sv_anchor(model, second)
            selective.assert_called_once_with(source, "fifo", unit_ranges=[(0, 30, 1, 1)])
        self.assertEqual(first["anchorKind"], "sv_ast")
        self.assertEqual(first, second)


class ReviewTests(unittest.TestCase):
    def test_named_sv_cache_reused_only_for_unchanged_source(self):
        art = "ART-RTL"
        named = self.model.sv_named_units(art)
        lock = self.model._sv_unit_lock
        class GuardedCache(dict):
            def items(self):
                if not lock.locked():
                    raise AssertionError("Snapshot cache copied without its lock")
                return super().items()
        self.model.sv_module_names = GuardedCache(self.model.sv_module_names)
        self.model.sv_unit_ranges = GuardedCache(self.model.sv_unit_ranges)
        self.model._sv_named_cache = GuardedCache(self.model._sv_named_cache)
        warm = model_loader.load(self.project, previous=self.model)
        self.assertIs(warm.sv_named_units(art), named)
        rtl = self.project / self.model.records[art]["path"]
        rtl.write_text("// changed source\n" + rtl.read_text(encoding="utf8"), encoding="utf8")
        changed = model_loader.load(self.project, previous=warm)
        self.assertNotIn(art, changed._sv_named_cache)
        self.assertIsNot(changed.sv_named_units(art), named)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = shutil.copytree(ROOT / "examples/sync_fifo", Path(tmp.name) / "fixture",
                                       ignore=shutil.ignore_patterns(".sael-cache"))
        self.sidecar = self.project / ".sael"
        self.reload()

    def reload(self):
        self.model = model_loader.load(self.project)
        self.target = self.model.records[TARGET]
        self.state = reviews.describe(self.model, self.target)
        self.request = dict(profileId=self.model.profile, expectedSnapshotId=self.model.snapshot_id)
        self.body = dict(self.request, targetId=TARGET, targetDigest=self.state["targetDigest"],
                         decision="approved", reason="Check both guard and pointer update")

    def write(self, body, path=REVIEW):
        return reviews.write(self.project, self.model, path, body)

    def test_trace_review_shows_changes_against_immutable_approved_basis(self):
        original_body = self.body.copy()
        review_id = self.write(original_body)
        self.reload()
        review_path = self.sidecar / "reviews" / (review_id + ".json")
        original_review = review_path.read_bytes()
        trace_path = next(path for path in (self.sidecar / "traces").rglob("*.json")
                          if json.loads(path.read_text(encoding="utf8")).get("id") == TARGET)
        trace = json.loads(trace_path.read_text(encoding="utf8"))
        old_reason = trace["rationale"]
        trace["rationale"] = "Updated candidate rationale"
        trace_path.write_text(json.dumps(trace), encoding="utf8")
        self.reload()
        state = reviews.describe(self.model, self.model.records[TARGET])
        self.assertEqual("stale", state["reviewState"])
        self.assertEqual(dict(previous=old_reason, current=trace["rationale"]),
                         state["reviewChanges"]["fields"]["rationale"])
        self.assertEqual(original_review, review_path.read_bytes())
        with self.assertRaises(reviews.Conflict):
            self.write(dict(original_body, expectedSnapshotId=self.model.snapshot_id))
        new_review = self.write(dict(original_body, expectedSnapshotId=self.model.snapshot_id,
                                     targetDigest=state["targetDigest"]))
        self.reload()
        self.assertEqual(review_id, self.model.records[new_review]["previousReviewId"])
        self.assertEqual("approved", reviews.describe(self.model, self.model.records[TARGET])["reviewState"])

    def test_group_approval_requires_all_confirmed_targets(self):
        member = {k: self.body[k] for k in ('targetId', 'targetDigest', 'decision', 'reason')}
        group = dict(self.request, reviews=[member], confirmedIds=[])
        with self.assertRaises(ValueError):
            self.write(group)
        other = next(r for r in self.model.records.values() if r['kind'] == 'Requirement')
        mixed = dict(member, targetId=other['id'], targetDigest='stale')
        with self.assertRaisesRegex(ValueError, 'share kind'):
            self.write(dict(self.request, reviews=[member, mixed], confirmedIds=[member['targetId'], other['id']]))
        import hashlib
        other_digest = self.model.target_digest(other['id'])
        seed = next(str(n) for n in range(1000) if hashlib.sha256((str(n)+'\n'+other['id']).encode()).digest() <
                    hashlib.sha256((str(n)+'\n'+member['targetId']).encode()).digest())
        audit = dict(seed=seed, size=1, population=[dict(id=member['targetId'], digest=member['targetDigest']),
                                                   dict(id=other['id'], digest=other_digest)])
        with self.assertRaisesRegex(ValueError, 'Only sampled'):
            self.write(dict(self.request, reviews=[member], confirmedIds=[member['targetId']], sampleAudit=audit))
        with self.assertRaisesRegex(ValueError, 'Sample population changed'):
            self.write(dict(self.request, reviews=[member], confirmedIds=[member['targetId']],
                            sampleAudit=dict(seed='seed', size=1, population=[dict(id='MISSING', digest='x')])))
        group['confirmedIds'] = [member['targetId']]
        group['sampleAudit'] = dict(seed='audit-42', size=1, population=[
            dict(id=member['targetId'], digest=member['targetDigest'])])
        before = set(self.sidecar.rglob('*.json'))
        preview = reviews.preview_review_group(self.project, self.model, group)
        self.assertEqual(preview['targets'][0]['id'], member['targetId'])
        self.assertEqual(before, set(self.sidecar.rglob('*.json')))
        with self.assertRaises(reviews.Conflict):
            self.write(group)
        with self.assertRaises(reviews.Conflict):
            self.write(dict(group, previewDigest=preview['previewDigest'],
                            reviews=[dict(member, reason='Changed after preview')]))
        self.assertEqual(before, set(self.sidecar.rglob('*.json')))
        group['previewDigest'] = preview['previewDigest']
        ids = self.write(group)
        self.reload()
        self.assertEqual(self.model.records[ids[0]]['decision'], 'approved')
        self.assertEqual(self.model.records[ids[0]]['extensions']['sampleAudit']['seed'], 'audit-42')

    def test_incremental_snapshot_reuses_anchor_spans_with_resolution_state(self):
        warm = model_loader.load(self.project, previous=self.model)
        self.assertEqual(warm.resolved, self.model.resolved)
        self.assertEqual(warm.anchor_spans, self.model.anchor_spans)
        self.assertIn("TR-RTL-001", warm.valid_traces)

    def test_group_publication_failure_leaves_no_partial_reviews(self):
        targets = [r for r in self.model.records.values() if r['kind'] == 'Requirement'
                   and reviews.describe(self.model, r)['canApprove']][:2]
        self.assertEqual(len(targets), 2)
        members = [dict(targetId=r['id'], targetDigest=self.model.target_digest(r['id']),
                        decision='approved', reason='Checked source') for r in targets]
        group = dict(self.request, reviews=members, confirmedIds=[r['id'] for r in targets])
        preview = reviews.preview_review_group(self.project, self.model, group)
        self.assertEqual([r['id'] for r in preview['targets']], group['confirmedIds'])
        group['previewDigest'] = preview['previewDigest']
        before = set(self.sidecar.rglob('*.json'))
        save = reviews._save
        calls = []
        def fail_second(path, record):
            calls.append(record['targetId'])
            if len(calls) == 2:
                raise OSError('Simulated write failure')
            save(path, record)
        with patch('reviews._save', side_effect=fail_second), self.assertRaises(OSError):
            self.write(group)
        self.assertEqual(before, set(self.sidecar.rglob('*.json')))
        self.assertEqual(len(self.write(group)), 2)

    def test_batch_is_atomic_and_snapshot_bound(self):
        first = dict(deepcopy(self.target), id="TR-BATCH-ONE", rationale="Check guard")
        second = dict(deepcopy(self.target), id="TR-BATCH-TWO", rationale="Check pointer")
        request = dict(self.request, records=[first, second])
        before = set(self.sidecar.rglob("*.json"))
        with self.assertRaises(reviews.Conflict):
            reviews.write_proposal_batch(self.project, self.model, dict(request, expectedSnapshotId="stale"))
        with self.assertRaises(ValueError):
            reviews.write_proposal_batch(self.project, self.model, dict(request, records=[first, first]))
        with self.assertRaises(ValueError):
            reviews.write_proposal_batch(self.project, self.model, dict(request, records=[first, dict(second, rationale=" ")]))
        self.assertEqual(before, set(self.sidecar.rglob("*.json")))
        self.assertEqual(reviews.write_proposal_batch(self.project, self.model, request),
                         ["TR-BATCH-ONE", "TR-BATCH-TWO"])
        self.reload()
        self.assertIn("TR-BATCH-ONE", self.model.records)
        self.assertIn("TR-BATCH-TWO", self.model.records)

    def test_proposals_do_not_increase_approved_matrix_counts(self):
        from api_read import View

        def cell(model, target):
            trace = model.records[target]
            view = View(model)
            row = view._row(model.records[trace["from"]["id"]])
            return next(c for c in row["cells"] if c["relation"] == trace["relation"])

        before = cell(self.model, TARGET)
        candidate = dict(deepcopy(self.target), id="TR-AT012-CANDIDATE")
        reviews.write_proposal_batch(self.project, self.model, dict(self.request, records=[candidate]))
        self.reload()
        proposed = cell(self.model, candidate["id"])
        self.assertEqual(proposed["approved"], before["approved"])
        self.assertEqual(proposed["proposed"], before["proposed"] + 1)
        target = self.model.records[candidate["id"]]
        state = reviews.describe(self.model, target)
        self.write(dict(self.request, targetId=target["id"], targetDigest=state["targetDigest"],
                        decision="approved", reason="Checked candidate against source"))
        self.reload()
        approved = cell(self.model, candidate["id"])
        self.assertEqual(approved["approved"], before["approved"] + 1)
        self.assertEqual(approved["proposed"], before["proposed"])

    def test_ai_origin_candidate_does_not_increase_approved_matrix_counts(self):
        from api_read import View

        def cell(model, target):
            trace = model.records[target]
            row = View(model)._row(model.records[trace["from"]["id"]])
            return next(c for c in row["cells"] if c["relation"] == trace["relation"])

        before = cell(self.model, TARGET)
        candidate = dict(deepcopy(self.target), id="TR-AT012-AI-CANDIDATE", origin="ai", proposalMetadata=dict(
            model="test-model", templateVersion="1", generatedAt="2026-12-22T00:00:00Z", inputDigest="a" * 64,
            searchedArtifacts=[]))
        reviews.write_proposal_batch(self.project, self.model, dict(self.request, records=[candidate]))
        self.reload()
        self.assertEqual(self.model.records[candidate["id"]]["origin"], "ai")
        self.assertEqual(reviews.describe(self.model, self.model.records[candidate["id"]])["reviewState"], "proposed")
        proposed = cell(self.model, candidate["id"])
        self.assertEqual(proposed["approved"], before["approved"])
        self.assertEqual(proposed["proposed"], before["proposed"] + 1)

    def test_review_chain_and_conflict(self):
        self.assertEqual(self.state["reviewState"], "proposed")
        self.assertFalse(self.model.by_kind["Review"])
        for key in ("expectedSnapshotId", "profileId", "targetDigest"):
            with self.assertRaises(reviews.Conflict):
                self.write(dict(self.body, **{key: "other"}))
        for change in (dict(decision="proposed"), dict(reason=" "), dict(reviewer="other")):
            with self.assertRaises(ValueError):
                self.write(dict(self.body, **change))
        self.assertFalse((self.sidecar / "reviews").exists())
        initial = self.body
        first = self.write(initial)
        self.reload()
        self.assertEqual(self.state["reviewState"], "approved")
        with self.assertRaises(reviews.Conflict):
            self.write(initial)
        second = self.write(dict(self.body, decision="rejected"))
        self.reload()
        self.assertEqual(self.state["reviewState"], "rejected")
        self.assertEqual(self.model.records[second]["previousReviewId"], first)
        self.assertEqual(self.model.records[first]["decision"], "approved")
        branch = dict(self.model.records[second], id="REV-FORK")
        (self.sidecar / "reviews/branch.json").write_text(json.dumps(branch), "utf8")
        self.reload()
        with self.assertRaises(reviews.Conflict):
            self.write(self.body)

    def test_old_snapshot_write_is_rejected_without_touching_history(self):
        stale = self.body
        first = self.write(stale)
        self.reload()
        files = {p: p.read_bytes() for p in self.sidecar.rglob("*.json")}
        for decision in ("approved", "rejected"):
            with self.assertRaises(reviews.Conflict):
                self.write(dict(stale, decision=decision))
        self.assertEqual(files, {p: p.read_bytes() for p in self.sidecar.rglob("*.json")})
        self.reload()
        self.assertEqual(self.state["reviewState"], "approved")
        self.assertEqual(self.state["previousReviewId"], first)

    def test_stale_anchor_blocks_approval(self):
        self.write(self.body)
        rtl = self.project / "rtl/sync_fifo.sv"
        original = rtl.read_bytes()
        changed = original.replace(b"else if (wr_accept)", b"else if (!wr_accept)")
        self.assertNotEqual(original, changed)
        rtl.write_bytes(changed)
        self.reload()
        self.assertEqual(self.state["reviewState"], "stale")
        self.assertFalse(self.state["canApprove"])
        with self.assertRaises(ValueError):
            self.write(self.body)

    def _requirement_body(self, model):
        state = reviews.describe(model, model.records["REQ-FIFO-001"])
        return dict(profileId=model.profile, expectedSnapshotId=model.snapshot_id, targetId="REQ-FIFO-001",
                    targetDigest=state["targetDigest"], decision="approved", reason="Matches the specification text")

    def test_requirement_approves_against_specification_anchor(self):
        self.assertTrue(reviews.describe(self.model, self.model.records["REQ-FIFO-001"])["canApprove"])
        self.write(self._requirement_body(self.model))

    def test_rtl_only_requirement_cannot_be_approved(self):
        path = self.project / ".sael" / "requirements" / "REQ-FIFO-001.json"
        requirement = json.loads(path.read_text(encoding="utf8"))
        requirement["sourceAnchors"] = ["ANC-RTL-WR-GUARD"]
        path.write_text(json.dumps(requirement), encoding="utf8")
        self.reload()
        self.assertFalse(reviews.describe(self.model, self.model.records["REQ-FIFO-001"])["canApprove"])
        with self.assertRaises(ValueError):
            self.write(self._requirement_body(self.model))

    def test_changed_spec_source_invalidates_trace_approval(self):
        review_id = self.write(self.body)
        self.reload()
        self.assertEqual(self.state["reviewState"], "approved")
        spec = self.project / "specs/fifo.md"
        original = spec.read_bytes()
        changed = original.replace(b"wr_accept", b"wr_accept_changed")
        self.assertNotEqual(original, changed)
        spec.write_bytes(changed)
        self.reload()
        self.assertNotIn(TARGET, self.model.reviews)
        self.assertEqual(self.state["reviewState"], "stale")
        self.assertFalse(self.state["canApprove"])
        self.assertEqual(self.state["previousReviewId"], review_id)
        self.assertEqual(self.model.records[review_id]["decision"], "approved")
        self.assertEqual(self.model.records[review_id]["targetDigest"], self.body["targetDigest"])
        self.assertTrue(any(d["ruleId"] == "REV-001" and d["entityId"] == TARGET
                            for d in self.model.diagnostics))

    def _cell(self, model, target):
        from api_read import View
        trace = model.records[target]
        row = View(model)._row(model.records[trace["from"]["id"]])
        return next(c for c in row["cells"] if c["relation"] == trace["relation"])

    def test_candidate_approval_then_source_edits_block_stale_concurrent_approval(self):
        before = self._cell(self.model, TARGET)
        candidate = dict(deepcopy(self.target), id="TR-COMPOSITE-CANDIDATE")
        reviews.write_proposal_batch(self.project, self.model, dict(self.request, records=[candidate]))
        self.reload()
        self.assertEqual(reviews.describe(self.model, self.model.records[candidate["id"]])["reviewState"], "proposed")
        self.assertNotIn(candidate["id"], self.model.reviews)
        self.assertEqual(self._cell(self.model, candidate["id"])["approved"], before["approved"])

        approved = self.write(self.body)
        self.reload()
        self.assertEqual(self.state["reviewState"], "approved")
        self.assertEqual(self._cell(self.model, TARGET)["approved"], before["approved"] + 1)
        approved_body = dict(self.body)

        rtl = self.project / "rtl/sync_fifo.sv"
        original_rtl = rtl.read_bytes()
        rtl.write_bytes(original_rtl.replace(b"else if (wr_accept)", b"else if (!wr_accept)"))
        self.reload()
        self.assertEqual(self.state["reviewState"], "stale")
        self.assertFalse(self.state["canApprove"])
        self.assertEqual(self.state["previousReviewId"], approved)
        self.assertEqual(self._cell(self.model, TARGET)["approved"], before["approved"])

        spec = self.project / "specs/fifo.md"
        original_spec = spec.read_bytes()
        spec.write_bytes(original_spec.replace(b"wr_accept", b"wr_accept_changed"))
        self.reload()
        self.assertEqual(self.state["reviewState"], "stale")
        self.assertEqual(self.state["previousReviewId"], approved)
        files = {p: p.read_bytes() for p in self.sidecar.rglob("*.json")}

        with self.assertRaises(reviews.Conflict):
            self.write(approved_body)
        self.assertEqual(files, {p: p.read_bytes() for p in self.sidecar.rglob("*.json")})
        self.assertNotIn(TARGET, self.model.reviews)
        self.assertEqual(self.model.records[approved]["decision"], "approved")
        self.assertEqual(self.model.records[approved]["targetDigest"], approved_body["targetDigest"])
        self.assertEqual(self.model.records[candidate["id"]]["lifecycle"], "draft")
        candidate_state = reviews.describe(self.model, self.model.records[candidate["id"]])
        self.assertEqual(candidate_state["reviewState"], "invalid")
        self.assertFalse(candidate_state["canApprove"])
        self.assertEqual(self._cell(self.model, TARGET)["approved"], before["approved"])

    def approve(self, target_id):
        self.reload()
        state = reviews.describe(self.model, self.model.records[target_id])
        return self.write(dict(self.request, targetId=target_id, targetDigest=state["targetDigest"],
                               decision="approved", reason="Checked against specification"))

    def test_unrelated_approved_links_survive_spec_change(self):
        edited, kept = "TR-RTL-002", ("TR-RTL-003-B", "TR-RTL-001")
        review_ids = {target_id: self.approve(target_id) for target_id in (edited, *kept)}
        self.reload()
        baseline = self.model
        for target_id in (edited, *kept):
            self.assertEqual(reviews.describe(self.model, self.model.records[target_id])["reviewState"], "approved")
        spec = self.project / "specs/fifo.md"
        original = spec.read_bytes()
        changed = original.replace("readを受理せず".encode("utf8"), "readを受理しない".encode("utf8"))
        self.assertNotEqual(original, changed)
        spec.write_bytes(changed)
        self.reload()
        changed_state = reviews.describe(self.model, self.model.records[edited])
        self.assertEqual(changed_state["reviewState"], "stale")
        self.assertFalse(changed_state["canApprove"])
        self.assertEqual(changed_state["previousReviewId"], review_ids[edited])
        self.assertEqual(self.model.records[review_ids[edited]]["decision"], "approved")
        self.assertTrue(changed_state["reviewChanges"]["sources"])
        for target_id in kept:
            state = reviews.describe(self.model, self.model.records[target_id])
            self.assertEqual(state["reviewState"], "approved", target_id)
            self.assertEqual(state["previousReviewId"], review_ids[target_id])
            self.assertIn(target_id, self.model.reviews)
        self.assertFalse(any(d["ruleId"] == "REV-001" and d["entityId"] in kept
                             for d in self.model.diagnostics))
        from change_impact import compare
        impact = {row["id"]: row for row in compare(baseline, self.model)}
        self.assertEqual(impact[edited]["requiredAction"], "review")
        for target_id in kept:
            self.assertNotIn(target_id, impact)

    def test_spec_lines_moved_by_insertion_keep_unique_approvals(self):
        targets = ("TR-RTL-001", "TR-RTL-002", "TR-RTL-003-A", "TR-RTL-003-B")
        for target_id in targets:
            self.approve(target_id)
        spec = self.project / "specs/fifo.md"
        spec.write_bytes("補足の追加行\n".encode("utf8") + spec.read_bytes())
        self.reload()
        for target_id in targets:
            state = reviews.describe(self.model, self.model.records[target_id])
            self.assertEqual(state["reviewState"], "approved", target_id)
            self.assertTrue(state["canApprove"], target_id)

    def test_ambiguous_spec_text_after_insertion_requires_review(self):
        self.approve("TR-RTL-002")
        spec = self.project / "specs/fifo.md"
        lines = spec.read_bytes().split(b"\n")
        spec.write_bytes(b"\n".join([lines[34], *lines]))
        self.reload()
        state = reviews.describe(self.model, self.model.records["TR-RTL-002"])
        self.assertEqual(state["reviewState"], "stale")
        self.assertFalse(state["canApprove"])

    def test_inverted_write_condition_requires_new_review(self):
        target = self.model.records["TR-RTL-003-A"]
        state = reviews.describe(self.model, target)
        body = dict(self.request, targetId=target["id"], targetDigest=state["targetDigest"],
                    decision="approved", reason="Reviewed write admission condition")
        review_id = self.write(body)
        self.reload()
        self.assertEqual(reviews.describe(self.model, self.model.records[target["id"]])["reviewState"], "approved")
        rtl = self.project / "rtl/sync_fifo.sv"
        before = rtl.read_bytes()
        after = before.replace(b"wr_en && !full", b"wr_en && full")
        self.assertNotEqual(before, after)
        rtl.write_bytes(after)
        self.reload()
        state = reviews.describe(self.model, self.model.records[target["id"]])
        self.assertEqual(state["reviewState"], "stale")
        self.assertFalse(state["canApprove"])
        self.assertEqual(state["previousReviewId"], review_id)
        self.assertEqual(self.model.records[review_id]["decision"], "approved")
        self.assertNotIn(target["id"], self.model.valid_traces)

    def test_comment_shift_preserves_approved_trace(self):
        target = self.model.records["TR-RTL-003-A"]
        state = reviews.describe(self.model, target)
        body = dict(self.request, targetId=target["id"], targetDigest=state["targetDigest"],
                    decision="approved", reason="Reviewed write admission condition")
        review_id = self.write(body)
        self.reload()
        target = self.model.records[target["id"]]
        anchors = [ref["anchorId"] for ref in target["anchors"]]
        before = {key: self.model.anchor_spans[key]["startLine"] for key in anchors}
        rtl = self.project / "rtl/sync_fifo.sv"
        rtl.write_bytes(b"// relocation comment\n" * 10 + rtl.read_bytes())
        self.reload()
        state = reviews.describe(self.model, self.model.records[target["id"]])
        self.assertEqual(state["reviewState"], "approved")
        self.assertEqual(state["previousReviewId"], review_id)
        self.assertIn(target["id"], self.model.valid_traces)
        for key in anchors:
            self.assertIn(key, self.model.resolved)
            self.assertEqual(self.model.anchor_spans[key]["startLine"], before[key] + 10)

    def test_duplicate_relocated_range_cannot_keep_approval(self):
        target = self.model.records["TR-RTL-003-A"]
        state = reviews.describe(self.model, target)
        self.write(dict(self.request, targetId=target["id"], targetDigest=state["targetDigest"],
                        decision="approved", reason="Reviewed write admission condition"))
        self.reload()
        rtl = self.project / "rtl/sync_fifo.sv"
        data = rtl.read_bytes()
        line = next(line for line in data.splitlines(keepends=True) if b"assign wr_accept" in line)
        rtl.write_bytes(data.replace(line, line + line))
        self.reload()
        state = reviews.describe(self.model, self.model.records[target["id"]])
        self.assertEqual(state["reviewState"], "stale")
        self.assertFalse(state["canApprove"])
        self.assertIn("ANC-RTL-WR-ACCEPT", self.model.ambiguous_anchors)

    def test_requirement_review_digest_includes_source_anchor(self):
        req = self.model.records["REQ-FIFO-003-A"]
        anchor_id = req["sourceAnchors"][0]
        before = self.model.target_digest(req["id"])
        anchor_path = next(p for p in self.sidecar.rglob("*.json")
                           if json.loads(p.read_text(encoding="utf8")).get("id") == anchor_id)
        anchor = json.loads(anchor_path.read_text(encoding="utf8"))
        anchor["title"] += " revised"
        anchor_path.write_text(json.dumps(anchor), encoding="utf8")
        self.reload()
        self.assertNotEqual(before, self.model.target_digest(req["id"]))

    def test_atomic_proposal(self):
        draft = deepcopy(self.target)
        draft["id"] = "TR-MULTI"
        anchors = []
        for i, ref in enumerate(draft["anchors"]):
            anchor = dict(self.model.records[ref["anchorId"]], id=f"ANC-NEW-{i}")
            ref["anchorId"] = anchor["id"]
            anchors.append(anchor)
        draft["extensions"] = {"newAnchors": anchors}
        body = dict(self.request, record=draft)
        before = set(self.sidecar.rglob("*.json"))
        bad = deepcopy(body)
        bad["record"]["extensions"]["newAnchors"][1]["locator"]["textHash"] = "0" * 64
        with self.assertRaises(ValueError):
            self.write(bad, PROPOSE)
        with self.assertRaises(ValueError):
            self.write(dict(body, record=dict(draft, relation="observed_by")), PROPOSE)
        with patch.object(Path, "rename", side_effect=OSError("disk failure")):
            with self.assertRaises(OSError):
                self.write(body, PROPOSE)
        self.assertEqual(before, set(self.sidecar.rglob("*.json")))
        self.assertNotIn("ANC-NEW-0", self.model.records)
        key = self.write(body, PROPOSE)
        self.reload()
        self.assertIn(key, self.model.valid_traces)
        self.assertEqual(self.model.records[key]["lifecycle"], "draft")
        self.assertNotIn("extensions", self.model.records[key])
        self.assertTrue({"ANC-NEW-0", "ANC-NEW-1"} <= self.model.resolved)
        with self.assertRaises(reviews.Conflict):
            self.write(dict(self.request, record=draft), PROPOSE)


class RejectionLedgerTest(ReviewTests):
    def other_body(self):
        other = "TR-RTL-001"
        digest = reviews.describe(self.model, self.model.records[other])["targetDigest"]
        return dict(self.request, targetId=other, targetDigest=digest, decision="proposed",
                    reason="Guard condition revised after rejection")

    def test_reject_defer_reproposal_keep_history_and_stay_distinct(self):
        rejected = self.write(dict(self.body, decision="rejected", reason="Pointer update unproven"))
        self.reload()
        self.assertEqual(self.state["reviewState"], "rejected")
        deferred = self.write(dict(self.body, decision="deferred", reason="Wait for spec owner"))
        self.reload()
        self.assertEqual(self.state["reviewState"], "deferred")
        self.assertEqual(self.model.records[rejected]["decision"], "rejected")
        self.assertEqual(self.model.records[deferred]["previousReviewId"], rejected)

        for bad in (dict(reproposalOf="REV-MISSING"),
                    dict(decision="proposed", targetId=TARGET, reproposalOf=rejected),
                    dict(reproposalOf="")):
            with self.assertRaises(ValueError):
                self.write(dict(self.other_body(), **bad))
        with self.assertRaises(ValueError):
            self.write(dict(self.other_body(), reproposalOf=None, decision="proposed"))
        with self.assertRaises(ValueError):
            self.write({k: v for k, v in self.other_body().items() if k != "reproposalOf"})

        new = self.write(dict(self.other_body(), reproposalOf=rejected))
        self.reload()
        self.assertEqual(self.model.records[new]["reproposalOf"], rejected)
        self.assertEqual(self.model.records[new]["targetId"], "TR-RTL-001")
        state = reviews.describe(self.model, self.model.records["TR-RTL-001"])
        self.assertEqual((state["reviewState"], state["reproposalOf"]), ("reproposed", rejected))
        self.assertEqual(state["reproposalOrigin"]["id"], rejected)
        self.assertEqual(state["reproposalOrigin"]["reason"], self.model.records[rejected]["reason"])
        self.assertEqual(state["reviewReason"], self.model.records[new]["reason"])
        self.assertEqual((state["reproposalBasis"]["originReviewId"], state["reproposalBasis"]["targetId"]),
                         (rejected, TARGET))
        self.assertEqual(reviews.describe(self.model, self.model.records[TARGET])["reviewState"], "deferred")
        ledger = {row["reviewId"]: row for row in reviews.rejection_ledger(self.model)}
        self.assertEqual(set(ledger), {rejected, deferred})
        self.assertEqual([r["reviewId"] for r in ledger[rejected]["reproposals"]], [new])
        self.assertEqual(ledger[deferred]["reproposals"], [])
        self.assertEqual(self.model.records[new]["decision"], "proposed")

    def test_deferred_candidate_can_be_reproposed(self):
        deferred = self.write(dict(self.body, decision="deferred", reason="Wait for spec owner"))
        self.reload()
        new = self.write(dict(self.other_body(), reproposalOf=deferred))
        self.reload()
        state = reviews.describe(self.model, self.model.records["TR-RTL-001"])
        self.assertEqual((state["reviewState"], state["reproposalOf"]), ("reproposed", deferred))
        self.assertEqual(state["reproposalOrigin"]["decision"], "deferred")
        ledger = {row["reviewId"]: row for row in reviews.rejection_ledger(self.model)}
        self.assertEqual([r["reviewId"] for r in ledger[deferred]["reproposals"]], [new])


class ReproposalContentTest(unittest.TestCase):
    def model(self, statement_b):
        records = {
            "REV-1": dict(id="REV-1", kind="Review", decision="rejected", targetId="A", targetDigest="old",
                          extensions=dict(profileId="P", targetIdentity=reviews._target_identity(
                              dict(kind="Requirement"), "P"))),
            "A": dict(id="A", kind="Requirement", statement="shared", acceptance=[]),
            "B": dict(id="B", kind="Requirement", statement=statement_b, acceptance=[]),
        }
        return SimpleNamespace(records=records, profile="P")

    def body(self):
        return dict(reproposalOf="REV-1", targetId="B", targetDigest="new")

    def test_changed_content_under_new_id_is_reproposal(self):
        self.assertEqual(reviews._reproposal_origin(self.model("changed"), self.body(), None), "REV-1")

    def test_same_content_under_new_id_is_rejected_as_repeat(self):
        with self.assertRaises(ValueError):
            reviews._reproposal_origin(self.model("shared"), self.body(), None)

    def test_reproposal_rejects_different_component_and_profile(self):
        model = self.model("changed")
        model.records["B"]["componentRef"] = "OTHER"
        with self.assertRaisesRegex(ValueError, "scope"):
            reviews._reproposal_origin(model, self.body(), None)
        model.records["B"].pop("componentRef")
        model.profile = "OTHER"
        with self.assertRaisesRegex(ValueError, "profile"):
            reviews._reproposal_origin(model, self.body(), None)


if __name__ == "__main__":
    unittest.main()
