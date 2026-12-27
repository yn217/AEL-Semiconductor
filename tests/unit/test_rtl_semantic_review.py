import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".."))
import rtl_semantic_review as r


def linked():
    rec = r.new_record("REQ-1", "d1", "top.u_fifo")
    return r.set_link(rec, "LINKED", "human")


class T(unittest.TestCase):
    def test_t32_linked_is_not_match(self):
        self.assertEqual(linked()["semantic"], "UNKNOWN")

    def test_semantic_needs_link_and_human(self):
        with self.assertRaises(r.ReviewError):
            r.set_semantic(r.new_record("R", "d", "t"), "MATCH", "human")
        with self.assertRaises(r.ReviewError):
            r.set_semantic(linked(), "MATCH", "ai")
        self.assertEqual(r.set_semantic(linked(), "MISMATCH", "human")["semantic"], "MISMATCH")

    def test_t37_ai_agreement_not_approval(self):
        rec = r.add_ai_suggestion(linked(), "MATCH")
        self.assertEqual((rec["semantic"], rec["approval"]), ("UNKNOWN", None))

    def test_t39_stale_on_new_rtl(self):
        rec = r.set_semantic(linked(), "MATCH", "human")
        new = r.apply_rtl_revision(rec, "d2")
        self.assertEqual((new["link"], new["semantic"], new["approval"]), ("STALE", "UNKNOWN", None))
        self.assertIs(r.apply_rtl_revision(rec, "d1"), rec)
        candidate = r.set_link(rec, "CANDIDATE", "human")
        self.assertEqual((candidate["semantic"], candidate["approval"]), ("UNKNOWN", None))

    def test_t33_search_incomplete(self):
        self.assertEqual(r.classify_missing({"complete": False, "candidates": []}), "NOT_SEARCHED")
        self.assertEqual(r.classify_missing({"complete": True, "unanalyzedRanges": [[1, 2]], "candidates": []}), "NOT_SEARCHED")
        self.assertEqual(r.classify_missing({"complete": True, "candidates": []}), "NO_CANDIDATE_IN_SEARCHED_SCOPE")

    def test_t40_t41_cas_and_idempotency(self):
        store = {}
        a = r.save(store, linked(), 0, "k1")
        self.assertEqual(a["version"], 1)
        self.assertEqual(r.save(store, linked(), 0, "k1"), a)
        with self.assertRaises(r.ReviewError):
            r.save(store, r.new_record("REQ-1", "d1", "top.other"), 0, "k1")
        with self.assertRaises(r.ReviewError) as c:
            r.save(store, linked(), 0, "k2")
        self.assertEqual(c.exception.code, "VERSION_CONFLICT")
        self.assertEqual(store["records"]["REQ-1"]["version"], 1)

    def test_invalid_state(self):
        with self.assertRaises(r.ReviewError):
            r.set_link(linked(), "BOGUS", "human")


if __name__ == "__main__":
    unittest.main()
