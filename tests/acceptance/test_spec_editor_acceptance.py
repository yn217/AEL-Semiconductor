"""docs/67 acceptance (#447). Unimplemented items fail on purpose (no skip/xfail)."""
import hashlib
import importlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import spec_editor_model as m

# Isolated fixture. Expected values are written from the spec, not copied from output.
SPEC = ("# 章A\n\n| 項目 | 値 |\n|---|---|\n| a1 | 1 |\n| a2 | 2 |\n\n"
        "# 章B\n\n| 項目 | 値 |\n|---|---|\n| b1 | 9 |\n")


def dg(s):
    return hashlib.sha256(s.encode()).hexdigest()


def rows(prefix, vals):
    return [{"anchorId": f"{prefix}-r{i}", "digest": dg(v)} for i, v in enumerate(vals)]


def browser_observation():
    r = subprocess.run(["node", str(ROOT / "tests" / "workbench_spec_editor_acceptance_browser.cjs")],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def need_session():
    try:
        return importlib.import_module("spec_editor_session")
    except ImportError:
        raise AssertionError("not implemented: draft session (submit/undo/close/diff, #446) is absent")


class SpecEditorAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.obs = browser_observation()

    def test_ed_d01_read_only_source(self):
        o = self.obs["edD01"]
        self.assertEqual(o["readOnlyToolbar"], [])
        self.assertEqual(o["readOnlyElement"], {"editable": False, "reason": "read_only"})
        self.assertEqual(o["editableElement"]["editable"], True)
        self.assertEqual(o["unresolvedElement"]["reason"], "source_map_unresolved")
        self.assertIn("編集中ではありません", o["readOnlyApplyError"])
        self.assertEqual(o["readOnlyOps"], 0)
        s = need_session()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "spec.md"
            p.write_text(SPEC, encoding="utf-8")
            before = p.read_bytes()
            with self.assertRaises(s.WriteRejected):
                s.write_original(p, b"overwritten")
            self.assertEqual(p.read_bytes(), before)
            # normal side: the same edit builds a candidate in memory and leaves the original alone
            old = b"a2 | 2"
            start = before.index(old)
            op = self.cell_op("draft:op1", start, start + len(old), old, "a2 | X")
            self.assertEqual(s.apply_operations(before, [op]), before.replace(old, b"a2 | X"))
            self.assertEqual(p.read_bytes(), before)

    @staticmethod
    def cell_op(op_id, start, end, old, replacement):
        return {"id": op_id, "kind": "replace_span", "targetAnchorRef": "A-r1",
                "expectedOldDigest": hashlib.sha256(old).hexdigest(),
                "range": {"start": start, "end": end}, "replacement": replacement, "affectedEntityRefs": []}

    @staticmethod
    def chapter_rows(text, prefix_by_title):
        """{chapter title: [row line, ...]} for table body rows (header and separator excluded)."""
        out, title, seen = {}, None, 0
        for line in text.splitlines():
            if line.startswith("# "):
                title, seen = line[2:], 0
                out[title] = []
            elif line.startswith("|") and title is not None:
                seen += 1
                if seen > 2:
                    out[title].append(line)
        return out

    def test_ed_d02_table_cell_keeps_other_chapter_ids(self):
        a_old, b = rows("A", ["a1|1", "a2|2"]), rows("B", ["b1|9"])
        moved = m.resolve_row_move(a_old, [{"digest": dg("a2|2")}, {"digest": dg("a1|1")}])
        self.assertEqual([x["anchorId"] for x in moved], ["A-r1", "A-r0"])
        self.assertEqual(m.resolve_row_move(b, [{"digest": dg("b1|9")}])[0]["anchorId"], "B-r0")
        edited = m.resolve_row_move(a_old, [{"digest": dg("a1|1")}, {"digest": dg("a2|X")}])
        self.assertEqual(edited[1]["state"], "unknown")  # changed cell must not steal another ID
        dup = m.resolve_row_move(rows("A", ["a|1", "a|1"]), [{"digest": dg("a|1")}] * 2)
        self.assertTrue(all(x["state"] == "manual_review" for x in dup))
        # end to end: edit a chapter A cell, re-resolve both chapters from the candidate text
        s = need_session()
        src = SPEC.encode("utf-8")
        old = b"| a2 | 2 |"
        start = src.index(old)
        cand = s.apply_operations(src, [self.cell_op("draft:c1", start, start + len(old), old, "| a2 | X |")]).decode("utf-8")
        before, after = self.chapter_rows(SPEC, None), self.chapter_rows(cand, None)
        ids = {t: [f"{t}-r{i}" for i in range(len(r))] for t, r in before.items()}
        res = {t: m.resolve_row_move([{"anchorId": a, "digest": dg(r)} for a, r in zip(ids[t], before[t])],
                                     [{"digest": dg(r)} for r in after[t]]) for t in before}
        self.assertEqual([x["anchorId"] for x in res["章B"]], ids["章B"])  # unrelated chapter keeps its ID
        self.assertEqual([x["state"] for x in res["章B"]], ["resolved"])
        self.assertEqual(res["章A"][0]["anchorId"], "章A-r0")
        self.assertEqual(res["章A"][1]["state"], "unknown")
        # fault side: a stale expectedOldDigest is rejected and no candidate is produced
        bad = self.cell_op("draft:c2", start, start + len(old), b"| a2 | 9 |", "| a2 | X |")
        with self.assertRaises(s.DraftRejected) as ctx:
            s.apply_operations(src, [bad])
        self.assertEqual(ctx.exception.diagnostics[0]["code"], "old_digest_mismatch")

    def test_ed_d03_ime_undo(self):
        o = self.obs["edD03"]
        self.assertFalse(o["undoDuring"])  # undo is ignored while composing
        self.assertEqual(o["opsDuring"], 0)  # partial text is not committed
        self.assertIn("IME", o["validateDuring"])
        self.assertEqual((o["opsAfterEnd"], o["replacement"]), (1, "にほん"))  # grouped to one operation
        self.assertTrue(o["undoAfter"])
        self.assertEqual(o["opsAfterUndo"], 0)  # one undo removes the whole composition
        self.assertIn("重複", o["plainOverlapError"])  # fault side: without composition grouping, overlap is rejected

    def test_ed_d04_conflict_keeps_source(self):
        c = self.obs["diffChanged"]
        self.assertEqual(c["kind"], "merge")
        self.assertEqual(c["autoMerge"], "false")
        self.assertEqual((c["base"], c["theirs"], c["mine"]), ("旧版: 旧版", "現行原本: 現行", "自分の候補: 候補"))
        self.assertEqual(c["ops"], 1)  # draft input kept, nothing merged
        self.assertEqual(self.obs["diffSame"]["kind"], "diff")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "spec.md"
            p.write_text(SPEC, encoding="utf-8")
            before = p.read_bytes()
            self.assertEqual(m.check_base_version(
                {"draftId": "draft:1", "artifactId": "A", "baseSnapshotId": "S1", "baseDigest": dg("old"),
                 "revision": 0, "operations": [], "diagnostics": [], "status": "dirty"}, "S1", dg("new"))["state"], "conflict")
            self.assertEqual(p.read_bytes(), before)

    def test_ed_d05_dirty_close_cancel(self):
        o = self.obs["edD05"]
        self.assertEqual(o["cancel"], {"closed": False, "kept": 1})
        self.assertEqual(o["unspecified"], {"closed": False, "kept": 1})  # no choice never closes a dirty draft
        self.assertEqual((o["stateAfterCancel"], o["opsAfterCancel"]), ("dirty", 1))
        self.assertIn("save/discard/cancel", o["badChoice"])
        self.assertEqual(o["discard"], {"closed": True, "kept": 0})
        self.assertEqual(o["cleanClose"], {"closed": True, "kept": 0})

    def test_ed_d06_diff_and_impact_before_commit(self):
        s = self.obs["diffSame"]
        self.assertEqual(s["kind"], "diff")
        self.assertEqual((s["old"], s["candidate"]), ("旧: 旧文", "候補: 候補"))
        self.assertEqual((s["requirements"], s["anchors"], s["patterns"]),
                         ("要求: REQ-1", "アンカー: A-1", "パタン: PAT-1"))

    def test_gui_67_01_unrelated_chapter_ids(self):
        self.test_ed_d02_table_cell_keeps_other_chapter_ids()

    def test_gui_67_02_version_change_and_late_response(self):
        self.assertEqual(self.obs["version"], ["版 S1", "版 S2"])
        late = self.obs["late"]
        self.assertEqual(late["staleOld"], {"accepted": False, "reason": "stale_version"})
        self.assertEqual(late["fresh"], {"accepted": True})
        self.assertEqual(late["superseded"], {"accepted": False, "reason": "superseded"})
        self.assertEqual(late["latest"], {"accepted": True})

    def test_gui_67_03_bidirectional_navigation_and_history(self):
        sel = self.obs["guiSelection"]
        self.assertTrue(sel["chapter"]["accepted"])
        self.assertEqual(sel["cellFromWrongSource"]["reason"], "wrong_source")
        n = self.obs["nav"]
        self.assertEqual((n["toArtifact"]["side"], n["toArtifact"]["id"]), ("artifact", "RTL-1"))
        self.assertEqual((n["toSource"]["side"], n["toSource"]["id"]), ("source", "CH-A"))
        self.assertEqual((n["back"]["side"], n["back"]["id"]), ("artifact", "RTL-1"))  # history restore
        self.assertEqual((n["back2"]["side"], n["back2"]["id"]), ("source", "CH-A"))
        self.assertEqual((n["forward"]["side"], n["forward"]["id"]), ("artifact", "RTL-1"))
        self.assertEqual(n["noLink"], {"ok": False, "reason": "no_link"})  # no guessed target
        self.assertEqual(n["emptyJump"], {"ok": False, "reason": "no_selection"})

    def test_gui_67_04_viewports_themes_zoom(self):
        report = json.loads((ROOT / "evidence/browser/spec-editor-observations.json").read_text("utf-8"))
        actual = {(r["width"], r["height"], r["theme"], r["zoom"]) for r in report["observations"]
                  if r["shellCount"] == 1 and r["anchor"]}
        expected = {(w, h, theme, zoom) for w, h in ((1280, 720), (1920, 1080), (2560, 1440))
                    for theme in ("light", "dark") for zoom in (1.25, 1.5)}
        self.assertEqual(actual, expected)

    def test_gui_67_05_evidence_is_dom_not_image(self):
        self.assertTrue(self.obs["noInspector"])
        self.assertGreater(self.obs["opLog"], 0)
        report = json.loads((ROOT / "evidence/browser/spec-editor-observations.json").read_text("utf-8"))
        self.assertEqual(report["fixture"], "examples/sync_fifo")
        self.assertEqual([op["action"] for op in report["operations"]],
                         ["select", "add", "validate", "undo", "redo", "close-cancel", "discard"])
        self.assertTrue(report["operations"][0]["anchor"])


if __name__ == "__main__":
    unittest.main()
