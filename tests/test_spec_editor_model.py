import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import spec_editor_model as m

D = "a" * 64


def op(i, kind="replace_span", start=0, end=4, **kw):
    o = {"id": f"draft:op{i}", "kind": kind, "targetAnchorRef": "anc-1", "expectedOldDigest": D,
         "affectedEntityRefs": ["REQ-1"]}
    if kind in ("replace_span", "delete_span"):
        o["range"] = {"start": start, "end": end}
    if kind != "delete_span":
        o["replacement"] = "x"
    o.update(kw)
    return o


def draft(*ops, **kw):
    d = {"draftId": "draft:1", "artifactId": "art-1", "baseSnapshotId": "snap-1", "baseDigest": D,
         "revision": 0, "operations": list(ops), "diagnostics": [], "status": "editing"}
    d.update(kw)
    return d


def codes(diags):
    return {x["code"] for x in diags}


class SpecEditorModel(unittest.TestCase):
    def test_valid_draft_all_kinds(self):
        d = draft(op(1), op(2, "insert_before"), op(3, "insert_after"),
                  op(4, "delete_span", 10, 12), op(5, "sidecar_update"))
        self.assertEqual(m.check_draft(d), [])

    def test_missing_and_unknown_fields(self):
        d = draft(op(1))
        del d["revision"]
        self.assertIn("missing_field", codes(m.check_draft(d)))
        d = draft(op(1), extra=1)
        self.assertIn("unknown_field", codes(m.check_draft(d)))
        self.assertEqual(codes(m.check_draft([])), {"draft_shape"})

    def test_unknown_kind_and_status(self):
        self.assertIn("unknown_kind", codes(m.check_draft(draft(op(1, kind="move_span")))))
        self.assertIn("unknown_status", codes(m.check_draft(draft(status="merged"))))

    def test_range_end_exclusive_overlap(self):
        adjacent = draft(op(1, start=0, end=4), op(2, start=4, end=8))
        self.assertEqual(m.check_draft(adjacent), [])
        overlap = draft(op(1, start=0, end=5), op(2, start=4, end=8))
        self.assertIn("range_overlap", codes(m.check_draft(overlap)))
        nested = draft(op(1, start=0, end=20), op(2, start=2, end=3), op(3, start=10, end=12))
        self.assertEqual(sum(x["code"] == "range_overlap" for x in m.check_draft(nested)), 2)

    def test_range_invalid(self):
        self.assertIn("range_order", codes(m.check_draft(draft(op(1, start=5, end=2)))))
        self.assertIn("range_empty", codes(m.check_draft(draft(op(1, start=3, end=3)))))
        self.assertIn("range_value", codes(m.check_draft(draft(op(1, start=-1, end=2)))))
        self.assertIn("range_value", codes(m.check_draft(draft(op(1, start=True, end=2)))))
        o = op(1)
        del o["range"]
        self.assertIn("range_required", codes(m.check_draft(draft(o))))

    def test_replacement_rules(self):
        o = op(1)
        del o["replacement"]
        self.assertIn("replacement_required", codes(m.check_draft(draft(o))))
        self.assertIn("replacement_forbidden",
                      codes(m.check_draft(draft(op(1, "delete_span", replacement="x")))))

    def test_namespace_separation(self):
        self.assertIn("operation_id_namespace", codes(m.check_draft(draft(op(1, id="REQ-1")))))
        self.assertIn("draft_id_namespace", codes(m.check_draft(draft(draftId="art-1"))))
        self.assertIn("approved_id", codes(m.check_draft(draft(artifactId="draft:art"))))
        self.assertIn("duplicate_operation_id", codes(m.check_draft(draft(op(1), op(1, start=10, end=12)))))

    def test_digest_and_refs(self):
        self.assertIn("old_digest", codes(m.check_draft(draft(op(1, expectedOldDigest="abc")))))
        self.assertIn("base_digest", codes(m.check_draft(draft(baseDigest="ABC"))))
        self.assertIn("affected_refs", codes(m.check_draft(draft(op(1, affectedEntityRefs="REQ-1")))))

    def test_input_not_mutated(self):
        d = draft(op(1), op(2, start=2, end=6))
        before = copy.deepcopy(d)
        m.check_draft(d)
        self.assertEqual(d, before)

    def test_row_move_resolution(self):
        old = [{"anchorId": "a1", "digest": "r1"}, {"anchorId": "a2", "digest": "r2"},
               {"anchorId": "a3", "digest": "r3"}, {"anchorId": "a4", "digest": "r3"}]
        new = [{"digest": "r2"}, {"digest": "r1"}, {"digest": "r3"}, {"digest": "r9"}]
        res = m.resolve_row_move(old, new)
        self.assertEqual([r["state"] for r in res], ["resolved", "resolved", "manual_review", "unknown"])
        self.assertEqual([r["anchorId"] for r in res], ["a2", "a1", None, None])
        self.assertEqual(res[2]["candidates"], ["a3", "a4"])

    def test_row_move_duplicate_new_rows_need_manual(self):
        res = m.resolve_row_move([{"anchorId": "a1", "digest": "r1"}], [{"digest": "r1"}, {"digest": "r1"}])
        self.assertEqual([r["state"] for r in res], ["manual_review", "manual_review"])


    def test_base_version_match_and_conflict(self):
        d = draft(op(1))
        self.assertEqual(m.check_base_version(d, "snap-1", D), {"state": "match", "reasons": []})
        r = m.check_base_version(d, "snap-2", "b" * 64)
        self.assertEqual(r["state"], "conflict")
        self.assertEqual(r["reasons"], ["snapshot_mismatch", "digest_mismatch"])
        self.assertEqual(m.check_base_version(d, "snap-1", "b" * 64)["reasons"], ["digest_mismatch"])
        self.assertEqual(m.check_base_version(d, "snap-2", D)["reasons"], ["snapshot_mismatch"])

    def test_base_version_unknown_not_match(self):
        d = draft(op(1))
        for sid, dig in ((None, D), ("snap-1", None), ("snap-1", "xyz"), ("draft:s", D), ("", D)):
            self.assertEqual(m.check_base_version(d, sid, dig)["state"], "unknown")
        self.assertEqual(m.check_base_version([], "snap-1", D)["state"], "unknown")
        self.assertEqual(m.check_base_version({}, "snap-1", D)["state"], "unknown")

    def test_profile_is_not_a_draft_field(self):
        self.assertIn("unknown_field", codes(m.check_draft(draft(profileId="p1"))))

    def test_row_move_unknown_and_empty(self):
        self.assertEqual(m.resolve_row_move([], []), [])
        res = m.resolve_row_move([], [{"digest": "r1"}])
        self.assertEqual(res, [{"index": 0, "state": "unknown", "anchorId": None}])
        res = m.resolve_row_move([{"anchorId": "a1", "digest": "r1"}], [])
        self.assertEqual(res, [])

    def test_all_spec_statuses_accepted(self):
        for s in ("read_only", "editing", "dirty", "validating", "review_ready", "submitted",
                  "conflict", "discarded"):
            self.assertEqual(m.check_draft(draft(op(1), status=s)), [], s)


if __name__ == "__main__":
    unittest.main()
