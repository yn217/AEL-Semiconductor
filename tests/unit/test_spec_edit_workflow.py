import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
import spec_edit_workflow as w


class T(unittest.TestCase):
    def test_entry(self):
        ctx = dict(project="p", snapshot="s", profile="f", instance="i", canEdit=True, scope="fifo")
        self.assertEqual(w.check_entry("new_ip", ctx), [])
        self.assertEqual(w.check_entry("new_ip", dict(ctx, scope=None))[0]["code"], "scope_required")
        self.assertEqual(w.check_entry("x", ctx)[0]["code"], "unknown_entry")
        self.assertEqual(w.check_entry("edit_requirement", dict(ctx, canEdit=False))[0]["code"], "read_only")

    def test_values_distinct_and_req_accept(self):
        kinds = {w.value("blank")["kind"], w.value("undefined")["kind"], w.value("dont_care")["kind"],
                 w.value("value", 0)["kind"], w.value("not_applicable")["kind"]}
        self.assertEqual(len(kinds), 5)
        self.assertNotEqual(w.value("value", 0), w.value("blank"))
        with self.assertRaises(ValueError):
            w.value("dont_care", 1)
        base = dict(id="draft:1", title="t", anchor="a")
        self.assertEqual(w.check_requirement(dict(base, kind="REQ")), [])
        self.assertEqual(w.check_requirement(dict(base, kind="REQ", expected=1))[0]["code"], "kind_mixed")
        self.assertEqual(w.check_requirement(dict(base, kind="ACCEPT", effects=[]))[0]["code"], "kind_mixed")
        self.assertEqual(w.check_requirement(dict(base, kind="REQ", values={"x": 0}))[0]["code"], "value_kind")

    def test_no_reverse_inference_fifo(self):
        rows = w.combination_preview("!Full && WR_REQ", ["Full", "RD_REQ", "WR_REQ"], "WR_ACCEPT=1")
        self.assertEqual(len(rows), 8)
        hit = [r for r in rows if r["matched"]]
        self.assertEqual(len(hit), 2)
        full_row = [r for r in rows if r["inputs"] == {"Full": 1, "RD_REQ": 1, "WR_REQ": 1}][0]
        self.assertEqual(full_row["behavior"], {"state": "unspecified"})
        with self.assertRaises(ValueError):
            w.combination_preview("Foo", ["Full"], "x")
        with self.assertRaises(ValueError):
            w.parse_condition("a &&")

    def test_undo_save_cas_idempotent(self):
        s = w.EditSession(3, "a")
        s.edit("ab")
        s.edit("abc")
        s.undo()
        self.assertEqual(s.text, "ab")
        s.redo()
        self.assertEqual(s.text, "abc")
        self.assertEqual(s.autosave(), {"target": "draft", "approved": False, "published": False})
        self.assertFalse(s.request_review()["ok"])
        r1 = s.save("k", 3)
        self.assertTrue(r1["ok"])
        self.assertIs(s.save("k", 4), r1)
        self.assertEqual(s.base_revision, 4)
        self.assertTrue(s.request_review()["ok"])
        self.assertFalse(s.approved)
        c = w.EditSession(1, "x")
        c.edit("mine")
        res = c.save("k2", 2)
        self.assertEqual((res["code"], c.text, c.draft), ("conflict", "mine", "mine"))

    def test_ime_keyboard(self):
        self.assertIsNone(w.handle_key({"key": "s", "ctrl": True}, composing=True))
        self.assertIsNone(w.handle_key({"key": "s", "ctrl": True, "isComposing": True}, composing=False))
        self.assertEqual(w.handle_key({"key": "s", "ctrl": True}, composing=False), "save")
        self.assertEqual(w.handle_key({"key": "ArrowDown", "alt": True}, composing=False), "next")

    def test_ai_delete_paste(self):
        s = w.EditSession(2, "")
        cand = {"targetRevision": 2, "parts": ["A", "B", "C"]}
        r = w.apply_ai_candidate(cand, s, [0, 2])
        self.assertEqual((s.text, r["approved"], r["stealFocus"]), ("AC", False, False))
        self.assertEqual(w.apply_ai_candidate(dict(cand, targetRevision=1), s, [1])["code"], "stale_candidate")
        self.assertEqual(s.text, "AC")
        d = w.apply_ai_candidate(cand, s, [1], sending_allowed=False)
        self.assertTrue(d["manualEditOk"])
        self.assertEqual(w.delete_impact("R1", [{"from": "R2", "to": "R1"}]),
                         {"referencedBy": ["R2"], "needsConfirm": True})
        self.assertFalse(w.delete_impact("R9", [])["needsConfirm"])
        p = w.paste_preview("a\tb\nc\td")
        self.assertEqual((p["original"], p["tableCandidate"], p["applied"]), ("a\tb\nc\td", [["a", "b"], ["c", "d"]], False))
        self.assertIsNone(w.paste_preview("plain text")["tableCandidate"])


if __name__ == "__main__":
    unittest.main()
