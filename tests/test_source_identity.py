import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import source_identity as si
from source_identity import Conflict, SourceLedger, element, manifest_digest


def doc(rows, page_shift=0):
    """rows: (local, kind, text, parent). Chain neighbours among siblings in order."""
    last = {}
    out = []
    for i, (lid, kind, text, parent) in enumerate(rows):
        prev = last.get(parent)
        out.append(element(lid, kind, text, {"kind": "pdf", "page": i // 3 + 1 + page_shift}, parent=parent, prev=prev))
        last[parent] = lid
    by = {e["local_id"]: e for e in out}
    for e in out:
        if e["prev"]:
            by[e["prev"]]["next"] = e["local_id"]
    return out


def by_to(entries):
    return {e["to"][0]: e for e in entries if len(e["to"]) == 1}


def by_from(entries):
    return {e["from"][0]: e for e in entries if len(e["from"]) == 1}


def key(elements):
    return manifest_digest(elements)


class Fixture:
    def __init__(self, test):
        self.dir = tempfile.TemporaryDirectory()
        test.addCleanup(self.dir.cleanup)
        self.ledger = SourceLedger(Path(self.dir.name) / "ledger.db")
        test.addCleanup(self.ledger.close)

    def commit(self, rev, elements, old=None, decisions=None, source="h-" + "x", doc_id="DOC-1"):
        r = (rev, key(elements))
        p = self.ledger.preview(doc_id, r, elements, source, old)
        self.ledger.commit(p, elements, source, decisions=decisions)
        return r, p


class MatchTest(unittest.TestCase):
    def test_manifest_digest_includes_location_and_context(self):
        a = doc([("P", "PARAGRAPH", "same text", None)])
        b = doc([("P", "PARAGRAPH", "same text", None)], page_shift=1)
        self.assertNotEqual(manifest_digest(a), manifest_digest(b))
        b[0]["locator"] = a[0]["locator"]
        b[0]["context_hash"] = "changed"
        self.assertNotEqual(manifest_digest(a), manifest_digest(b))

    def test_page_shift_and_moved_keeps_sources(self):
        rows = [("S4", "SECTION", "Reset", None)] + [("P%d" % i, "PARAGRAPH", "text %d" % i, "S4") for i in range(6)]
        old, new = doc(rows), doc(rows, page_shift=3)
        entries = si.match_revisions(old, new)
        self.assertTrue(all(e["decision"] == "AUTO_CONFIRMED" for e in entries))
        self.assertEqual({e["relation"] for e in entries}, {"MOVED"})
        self.assertEqual(by_from(entries)["P1"]["relation"], "MOVED")
        same = si.match_revisions(old, old)
        self.assertEqual({e["relation"] for e in same}, {"UNCHANGED"})

    def test_line_ending_difference_is_normalized_not_raw(self):
        old = doc([("A", "PARAGRAPH", "a\r\nb", None)])
        new = doc([("A", "PARAGRAPH", "a\nb", None)])
        (e,) = si.match_revisions(old, new)
        self.assertTrue(e["rawChanged"])
        self.assertFalse(e["meaningReview"])
        self.assertIn("normalized_only_difference", e["evidence"])
        self.assertEqual(e["decision"], "AUTO_CONFIRMED")

    def test_same_text_in_two_ips_not_merged_when_parent_distinguishes(self):
        rows = [("A", "SECTION", "FIFO-A", None), ("B", "SECTION", "FIFO-B", None),
                ("a1", "PARAGRAPH", "Reset中はWrite要求を受理しない。", "A"),
                ("b1", "PARAGRAPH", "Reset中はWrite要求を受理しない。", "B")]
        old = doc(rows)
        new = doc(rows)
        entries = by_from(si.match_revisions(old, new))
        self.assertEqual(entries["a1"]["to"], ["a1"])
        self.assertEqual(entries["b1"]["to"], ["b1"])
        swapped = [rows[1], rows[0], ("b1", "PARAGRAPH", rows[3][2], "B"), ("a1", "PARAGRAPH", rows[2][2], "A")]
        entries = by_from(si.match_revisions(old, doc(swapped)))
        self.assertEqual(entries["a1"]["to"], ["a1"])

    def test_indistinguishable_duplicates_are_ambiguous(self):
        t = "Reset中はWrite要求を受理しない。"
        old = doc([("x1", "PARAGRAPH", t, None), ("x2", "PARAGRAPH", t, None)])
        new = doc([("y1", "PARAGRAPH", t, None), ("y2", "PARAGRAPH", t, None)])
        entries = si.match_revisions(old, new)
        self.assertEqual([e["relation"] for e in entries], ["AMBIGUOUS"])
        self.assertEqual(entries[0]["decision"], "PROPOSED")

    def test_changed_text_is_proposed_not_auto(self):
        rows = [("P1", "PARAGRAPH", "first", None), ("P2", "PARAGRAPH", "Reset中はWrite要求を受理しない。", None), ("P3", "PARAGRAPH", "last", None)]
        old = doc(rows)
        new = doc([rows[0], ("Q2", "PARAGRAPH", "Reset解除後2サイクルはWrite要求を受理しない。", None), rows[2]])
        e = by_from(si.match_revisions(old, new))["P2"]
        self.assertEqual((e["relation"], e["decision"], e["meaningReview"]), ("MODIFIED", "PROPOSED", True))

    def test_split_and_merge_detected_as_proposals(self):
        old = doc([("A", "PARAGRAPH", "Write受理時はPointerを更新し、最終アドレスの場合は先頭に戻る。", None)])
        new = doc([("B", "PARAGRAPH", "Write受理時はPointerを更新し、", None), ("C", "PARAGRAPH", "最終アドレスの場合は先頭に戻る。", None)])
        (e,) = si.match_revisions(old, new)
        self.assertEqual((e["relation"], e["decision"], e["to"]), ("SPLIT", "PROPOSED", ["B", "C"]))
        (m,) = si.match_revisions(new, old)
        self.assertEqual((m["relation"], m["from"]), ("MERGED", ["B", "C"]))

    def test_table_rows_by_key_and_duplicate_row_keys(self):
        def row(lid, key, text):
            e = element(lid, "TABLE_ROW", text, {"line": 1}, key=key)
            return e
        old = [row("r1", "hdr|A", "A 1"), row("r2", "hdr|B", "B 2")]
        new = [row("n0", "hdr|C", "C 9"), row("n1", "hdr|A", "A 1"), row("n2", "hdr|B", "B 3")]
        r = by_from(si.match_revisions(old, new))
        self.assertEqual((r["r1"]["to"], r["r1"]["decision"]), (["n1"], "AUTO_CONFIRMED"))
        self.assertEqual((r["r2"]["relation"], r["r2"]["decision"]), ("MODIFIED", "PROPOSED"))
        dup = [row("d1", "hdr|A", "x"), row("d2", "hdr|A", "x")]
        self.assertEqual(si.match_revisions(old[:1], dup)[0]["relation"], "AMBIGUOUS")

    def test_footnote_and_figure_changes_need_review(self):
        old = [element("t", "TABLE_CELL", "5", {"p": 1}, context="note A")]
        new = [element("t", "TABLE_CELL", "5", {"p": 1}, context="note B")]
        (e,) = si.match_revisions(old, new)
        self.assertTrue(e["meaningReview"])
        fo = [element("f", "FIGURE", "Fig 1 title", {"p": 1}, key="Fig 1", content_hash="img1")]
        fn = [element("g", "FIGURE", "Fig 1 title", {"p": 1}, key="Fig 1", content_hash="img2")]
        (e,) = si.match_revisions(fo, fn)
        self.assertEqual((e["relation"], e["decision"]), ("MODIFIED", "PROPOSED"))

    def test_candidate_limit_truncates_to_unresolved(self):
        old = doc([("o%d" % i, "PARAGRAPH", "same", None) for i in range(5)])
        new = doc([("n%d" % i, "PARAGRAPH", "same", None) for i in range(5)])
        entries = si.match_revisions(old, new, max_candidates=3)
        self.assertEqual(entries[0]["relation"], "UNRESOLVED")
        self.assertIn("TRUNCATED", entries[0]["evidence"])

    def test_malformed_input_rejected(self):
        with self.assertRaises(Conflict):
            si.match_revisions(doc([("A", "PARAGRAPH", "a", None)]) * 2, [])
        bad = doc([("A", "PARAGRAPH", "a", None)])
        bad[0]["parent"] = "ZZ"
        with self.assertRaises(Conflict):
            si.match_revisions(bad, [])

    def test_large_insertion_keeps_ids_and_measures(self):
        rows = [("S%d" % s, "SECTION", "sec %d" % s, None) for s in range(40)]
        rows += [("P%d-%d" % (s, i), "PARAGRAPH", "para %d %d" % (s, i), "S%d" % s) for s in range(40) for i in range(50)]
        old = doc(rows)
        new = doc([("NEW", "SECTION", "front matter", None)] + rows, page_shift=3)
        truth = {e["local_id"]: e["local_id"] for e in old}
        entries = si.match_revisions(old, new)
        s = si.score(entries, truth)
        self.assertEqual((s["wrongCorrespondences"], s["recall"], s["unresolved"]), (0, 1.0, 0))
        m = si.measure(old, new)
        self.assertEqual(m["relations"]["ADDED"], 1)
        self.assertGreater(m["peakPythonBytes"], 0)


class TableAndIdentityTest(unittest.TestCase):
    def test_merged_cell_span_change_needs_review(self):
        old = [element("c", "TABLE_CELL", "5", {"p": 1}, span=(1, 1))]
        same = [element("c", "TABLE_CELL", "5", {"p": 1}, span=(1, 1))]
        merged = [element("c", "TABLE_CELL", "5", {"p": 1}, span=(2, 1))]
        (e,) = si.match_revisions(old, same)
        self.assertFalse(e["meaningReview"])
        (e,) = si.match_revisions(old, merged)
        self.assertTrue(e["meaningReview"])
        self.assertIn("context_changed", e["evidence"])

    def test_same_row_in_two_tables_is_held_or_distinguished_by_parent(self):
        def table(prefix, row_text):
            return [element(prefix, "TABLE", "tbl " + prefix, {"p": 1}),
                    element(prefix + "r1", "TABLE_ROW", row_text, {"p": 1}, parent=prefix),
                    element(prefix + "r2", "TABLE_ROW", row_text, {"p": 1}, parent=prefix, prev=prefix + "r1")]
        old = table("T1", "A 1") + table("T2", "B 2")
        new = table("T2", "B 2") + table("T1", "A 1")
        entries = si.match_revisions(old, new)
        tbl = by_from(entries)
        self.assertEqual(tbl["T1"]["to"], ["T1"])
        # duplicate identical rows inside one table stay held
        held = next(e for e in entries if "T1r1" in e["from"])
        self.assertEqual((held["relation"], held["decision"]), ("AMBIGUOUS", "PROPOSED"))
        self.assertEqual(held["to"], ["T1r1", "T1r2"])

    def test_independent_truth_set_with_ambiguous_hold(self):
        dup = "Reset中はWrite要求を受理しない。"
        old = doc([("o1", "PARAGRAPH", "alpha", None), ("o2", "PARAGRAPH", dup, None), ("o3", "PARAGRAPH", dup, None),
                   ("o4", "PARAGRAPH", "omega", None), ("o5", "PARAGRAPH", "removed text", None)])
        new = doc([("n0", "PARAGRAPH", "inserted", None), ("n3", "PARAGRAPH", "alpha", None), ("n2", "PARAGRAPH", dup, None),
                   ("n4", "PARAGRAPH", dup, None), ("n1", "PARAGRAPH", "omega", None)])
        truth = {"o1": "n3", "o2": "HOLD", "o3": "HOLD", "o4": "n1", "o5": None}
        s = si.score(si.match_revisions(old, new), truth)
        self.assertEqual(s["wrongCorrespondences"], 0)
        self.assertEqual(s["recall"], 1.0)
        self.assertGreaterEqual(s["unresolved"], 1)

    def test_scoring_counts_a_wrong_confirmed_pair(self):
        entries = [dict(decision="AUTO_CONFIRMED", **{"from": ["a"], "to": ["x"]})]
        s = si.score(entries, {"a": "HOLD"})
        self.assertEqual(s["wrongCorrespondences"], 1)

    def test_2000_page_fixture_measurement(self):
        pages = 2000
        rows = []
        for p in range(pages):
            if p % 50 == 0:
                rows.append(("S%d" % p, "SECTION", "section %d" % p, None))
            sec = "S%d" % (p - p % 50)
            rows.append(("P%d-a" % p, "PARAGRAPH", "page %d paragraph a" % p, sec))
            rows.append(("P%d-b" % p, "PARAGRAPH", "page %d paragraph b" % p, sec))
        old = doc(rows)
        new_rows = [("front%d" % i, "PARAGRAPH", "front matter %d" % i, None) for i in range(3)]
        new_rows += [("N" + r[0], r[1], r[2], None if r[3] is None else "N" + r[3]) for r in rows]
        new = doc(new_rows, page_shift=3)
        m = si.measure(old, new)
        truth = {r[0]: "N" + r[0] for r in rows}
        s = si.score(si.match_revisions(old, new), truth)
        self.assertEqual((s["wrongCorrespondences"], s["unresolved"], s["recall"]), (0, 0, 1.0))
        self.assertEqual(m["relations"]["ADDED"], 3)
        self.assertGreaterEqual(m["oldCount"], 2 * pages)
        self.assertEqual(m["candidateCount"], 0)
        rss = m["peakRssBytes"]
        self.assertTrue(rss is None or rss > 0)
        print("\n[measure] elements=%d seconds=%.2f peakPythonBytes=%d peakRssBytes=%s candidates=%d unresolved=%d wrong=%d"
              % (m["oldCount"], m["seconds"], m["peakPythonBytes"], rss, m["candidateCount"], s["unresolved"],
                 s["wrongCorrespondences"]))


class LedgerTest(unittest.TestCase):
    def test_source_rechecked_inside_transaction_before_commit(self):
        f = Fixture(self)
        elements = doc(self.rows)
        preview = f.ledger.preview('DOC-1', ('REV-A', key(elements)), elements, 'original')
        with self.assertRaises(Conflict):
            f.ledger.commit(preview, elements, lambda: 'changed')
        for table in ('revisions', 'sources', 'occurrences', 'lineage'):
            self.assertEqual(f.ledger.db.execute('SELECT count(*) FROM ' + table).fetchone()[0], 0)
        self.assertFalse(f.ledger.db.in_transaction)

    def test_anchor_origin_and_candidates_are_revision_scoped(self):
        f = Fixture(self)
        ra, _ = f.commit('REV-A', doc(self.rows))
        sid = f.ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='REV-A' AND local_id='P1'").fetchone()[0]
        a = f.ledger.occurrence(sid, *ra)
        f.ledger.link_anchor('ANC-MULTI', a['occurrence_id'])
        rb, _ = f.commit('REV-B', doc(self.rows, page_shift=3), ra)
        b = f.ledger.occurrence(sid, *rb)
        f.ledger.link_anchor('ANC-MULTI', b['occurrence_id'])
        ambiguous = f.ledger.resolve_anchor('ANC-MULTI')
        self.assertEqual(ambiguous['status'], 'AMBIGUOUS_ORIGIN')
        self.assertEqual(len(ambiguous['originCandidates']), 2)
        chosen = f.ledger.resolve_anchor('ANC-MULTI', rb, origin_revision=ra)
        self.assertEqual(chosen['origin']['occurrenceId'], a['occurrence_id'])
        self.assertEqual(chosen['current']['occurrenceId'], b['occurrence_id'])
        with self.assertRaises(KeyError):
            f.ledger.resolve_anchor('ANC-MULTI', origin_revision=('REV-X', ra[1]))

    def test_anchor_pending_candidates_do_not_leak_other_revisions(self):
        f = Fixture(self)
        ra, _ = f.commit('REV-A', doc(self.rows))
        sid = f.ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='REV-A' AND local_id='P1'").fetchone()[0]
        f.ledger.link_anchor('ANC-1', f.ledger.occurrence(sid, *ra)['occurrence_id'])
        changed = [self.rows[0], ('P1', 'PARAGRAPH', 'Reset解除後2サイクルはWrite要求を受理しない。', 'S'), self.rows[2]]
        rb, _ = f.commit('REV-B', doc(changed), ra)
        rc, _ = f.commit('REV-C', doc(changed, page_shift=5), ra)
        result = f.ledger.resolve_anchor('ANC-1', rb)
        self.assertEqual(result['status'], 'UNRESOLVED')
        self.assertEqual(len(result['candidates']), 1)
        revision = f.ledger.db.execute('SELECT revision_id FROM occurrences WHERE occurrence_id=?',
                                       (result['candidates'][0],)).fetchone()[0]
        self.assertEqual(revision, rb[0])
        self.assertNotEqual(rb[0], rc[0])

    def test_occurrence_id_collision_before_insert_is_retried(self):
        f = Fixture(self)
        real_uuid = uuid.uuid4
        repeated = iter([uuid.UUID(int=1), uuid.UUID(int=1)])
        def next_uuid():
            return next(repeated, None) or real_uuid()
        with patch.object(si.uuid, "uuid4", side_effect=next_uuid):
            f.commit("REV-A", doc(self.rows))
        self.assertEqual(f.ledger.db.execute("SELECT COUNT(*) FROM occurrences").fetchone()[0], 3)

    rows = [("S", "SECTION", "Reset", None), ("P1", "PARAGRAPH", "Reset中はWrite要求を受理しない。", "S"),
            ("P2", "PARAGRAPH", "other", "S")]

    def test_ids_persist_rerun_is_idempotent_old_reproducible(self):
        f = Fixture(self)
        a = doc(self.rows)
        ra, _ = f.commit("REV-A", a)
        b = doc(self.rows, page_shift=3)
        rb, p = f.commit("REV-B", b, ra)
        src = f.ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='REV-A' AND local_id='P1'").fetchone()[0]
        old_occ = f.ledger.occurrence(src, *ra)
        new_occ = f.ledger.occurrence(src, *rb)
        self.assertEqual(old_occ["locator"]["page"], 1)
        self.assertEqual(new_occ["locator"]["page"], 4)
        self.assertNotEqual(old_occ["occurrence_id"], new_occ["occurrence_id"])
        self.assertEqual(new_occ["parent_source_id"], f.ledger.occurrence(
            f.ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='REV-A' AND local_id='S'").fetchone()[0], *rb)["source_id"])
        count = f.ledger.db.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
        again = f.ledger.commit(p, b, "h-x")
        self.assertTrue(again["reused"])
        self.assertEqual(f.ledger.db.execute("SELECT COUNT(*) FROM sources").fetchone()[0], count)

    def test_modified_stays_pending_and_does_not_inherit(self):
        f = Fixture(self)
        ra, _ = f.commit("REV-A", doc(self.rows))
        changed = [self.rows[0], ("P1", "PARAGRAPH", "Reset解除後2サイクルはWrite要求を受理しない。", "S"), self.rows[2]]
        nb = doc(changed)
        rb, p = f.commit("REV-B", nb, ra)
        row = f.ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='REV-B' AND local_id='P1'").fetchone()
        self.assertIsNone(row[0])
        self.assertEqual(f.ledger.reevaluation_targets("DOC-1", rb), [])
        self.assertTrue(any(l["decision"] == "PROPOSED" for l in f.ledger.lineage_for("DOC-1")))
        with self.assertRaises(Conflict):
            f.commit("REV-C", doc(changed), rb)
        idx = next(e["index"] for e in p["entries"] if e["relation"] == "MODIFIED")
        sid = f.ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='REV-A' AND local_id='P1'").fetchone()[0]
        self.assertEqual(f.ledger.resolve_pending("DOC-1", rb, "P1", sid), sid)
        self.assertIn(sid, f.ledger.reevaluation_targets("DOC-1", rb))
        self.assertIsNotNone(idx)

    def test_pending_cannot_assign_unrelated_source_and_keeps_lineage(self):
        f = Fixture(self)
        ra, _ = f.commit('REV-A', doc(self.rows))
        ids = dict(f.ledger.db.execute("SELECT local_id,source_id FROM occurrences WHERE revision_id='REV-A'"))
        changed = [self.rows[0], ('P1', 'PARAGRAPH', 'Reset解除後2サイクルはWrite要求を受理しない。', 'S'), self.rows[2]]
        rb, _ = f.commit('REV-B', doc(changed), ra)
        with self.assertRaises(Conflict):
            f.ledger.resolve_pending('DOC-1', rb, 'P1', ids['P2'])
        self.assertEqual(f.ledger.resolve_pending('DOC-1', rb, 'P1', ids['P1']), ids['P1'])
        self.assertIn(ids['P1'], f.ledger.reevaluation_targets('DOC-1', rb))
        rows = f.ledger.db.execute("SELECT decision,supersedes FROM lineage WHERE decision='HUMAN_CONFIRMED'").fetchall()
        self.assertTrue(any(r['supersedes'] is not None for r in rows))

    def test_confirmed_modification_flags_reevaluation_and_anchor_never_inherits(self):
        f = Fixture(self)
        ra, _ = f.commit("REV-A", doc(self.rows))
        sid = f.ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='REV-A' AND local_id='P1'").fetchone()[0]
        occ = f.ledger.occurrence(sid, *ra)
        f.ledger.link_anchor("ANC-1", occ["occurrence_id"])
        changed = [self.rows[0], ("P1", "PARAGRAPH", "Reset解除後2サイクルはWrite要求を受理しない。", "S"), self.rows[2]]
        nb = doc(changed)
        p = f.ledger.preview("DOC-1", (("REV-B"), key(nb)), nb, "h", ra)
        idx = next(e["index"] for e in p["entries"] if e["relation"] == "MODIFIED")
        f.ledger.commit(p, nb, "h", decisions={idx: "confirm"}, actor="yn217")
        rb = ("REV-B", key(nb))
        self.assertEqual(f.ledger.reevaluation_targets("DOC-1", rb), [sid])
        r = f.ledger.resolve_anchor("ANC-1", rb)
        self.assertTrue(r["needsReevaluation"])
        self.assertFalse(r["inheritsVerification"])
        old = f.ledger.resolve_anchor("ANC-1")
        self.assertEqual(old["origin"]["revisionId"], "REV-A")

    def test_split_does_not_copy_links_and_old_id_is_history(self):
        f = Fixture(self)
        ra, _ = f.commit("REV-A", doc([("A", "PARAGRAPH", "Write受理時はPointerを更新し、最終アドレスの場合は先頭に戻る。", None)]))
        nb = doc([("B", "PARAGRAPH", "Write受理時はPointerを更新し、", None), ("C", "PARAGRAPH", "最終アドレスの場合は先頭に戻る。", None)])
        p = f.ledger.preview("DOC-1", ("REV-B", key(nb)), nb, "h", ra)
        f.ledger.commit(p, nb, "h", decisions={0: "confirm"})
        db = f.ledger.db
        old = db.execute("SELECT source_id FROM occurrences WHERE local_id='A'").fetchone()[0]
        kids = [r[0] for r in db.execute("SELECT source_id FROM occurrences WHERE revision_id='REV-B'")]
        self.assertNotIn(old, kids)
        self.assertEqual(len(set(kids)), 2)
        self.assertEqual(db.execute("SELECT status FROM sources WHERE source_id=?", (old,)).fetchone()[0], "SPLIT")

    def test_deleted_then_readded_is_candidate_not_revival(self):
        f = Fixture(self)
        ra, _ = f.commit("REV-A", doc(self.rows))
        sid = f.ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='REV-A' AND local_id='P1'").fetchone()[0]
        rb, _ = f.commit("REV-B", doc([self.rows[0], self.rows[2]]), ra)
        self.assertEqual(f.ledger.db.execute("SELECT status FROM sources WHERE source_id=?", (sid,)).fetchone()[0], "TOMBSTONE")
        nc = doc(self.rows)
        p = f.ledger.preview("DOC-1", ("REV-C", key(nc)), nc, "h", rb)
        cand = [e for e in p["entries"] if e.get("reviveCandidates")]
        self.assertEqual(cand[0]["reviveCandidates"], [sid])
        f.ledger.commit(p, nc, "h")
        self.assertIsNone(f.ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='REV-C' AND local_id='P1'").fetchone()[0])
        new_id = f.ledger.resolve_pending("DOC-1", ("REV-C", key(nc)), "P1")
        self.assertNotEqual(new_id, sid)
        self.assertEqual(f.ledger.db.execute("SELECT status FROM sources WHERE source_id=?", (sid,)).fetchone()[0], "TOMBSTONE")

    def test_source_changed_before_approval_is_rejected_without_writes(self):
        f = Fixture(self)
        a = doc(self.rows)
        p = f.ledger.preview("DOC-1", ("REV-A", key(a)), a, "hash1")
        with self.assertRaises(Conflict):
            f.ledger.commit(p, a, "hash2")
        self.assertEqual(f.ledger.db.execute("SELECT COUNT(*) FROM sources").fetchone()[0], 0)
        self.assertEqual(f.ledger.db.execute("SELECT COUNT(*) FROM revisions").fetchone()[0], 0)

    def test_old_revision_state_change_between_preview_and_commit(self):
        f = Fixture(self)
        ra, _ = f.commit("REV-A", doc(self.rows))
        nb = doc(self.rows, page_shift=1)
        p = f.ledger.preview("DOC-1", ("REV-B", key(nb)), nb, "h", ra)
        other = doc(self.rows[:2])
        with self.assertRaises(Conflict):
            f.ledger.commit(p, other, "h")
        self.assertIsNone(f.ledger.revision("DOC-1", "REV-B", key(nb)))

    def test_parallel_workers_do_not_duplicate_ids(self):
        f = Fixture(self)
        a = doc(self.rows)
        path = Path(f.dir.name) / "ledger.db"

        def work(_):
            ledger = SourceLedger(path)
            try:
                p = ledger.preview("DOC-1", ("REV-A", key(a)), a, "h")
                return ledger.commit(p, a, "h")["reused"]
            finally:
                ledger.close()
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(work, range(4)))
        self.assertEqual(results.count(False), 1)
        self.assertEqual(f.ledger.db.execute("SELECT COUNT(*) FROM sources").fetchone()[0], 3)

    def test_backup_restore_keeps_ids_and_lineage(self):
        f = Fixture(self)
        ra, _ = f.commit("REV-A", doc(self.rows))
        nb = doc(self.rows, page_shift=3)
        p = f.ledger.preview("DOC-1", ("REV-B", key(nb)), nb, "h-b", ra)
        f.ledger.commit(p, nb, "h-b", parser_digest="parser-1")
        backup = Path(f.dir.name) / "backup.db"
        import sqlite3
        dest = sqlite3.connect(str(backup))
        f.ledger.db.backup(dest)
        dest.close()
        restored = SourceLedger(backup)
        self.addCleanup(restored.close)
        q = "SELECT source_id, occurrence_id FROM occurrences ORDER BY occurrence_id"
        self.assertEqual([tuple(r) for r in restored.db.execute(q)], [tuple(r) for r in f.ledger.db.execute(q)])
        self.assertEqual(restored.lineage_for("DOC-1"), f.ledger.lineage_for("DOC-1"))
        self.assertEqual(restored.revision("DOC-1", "REV-B", key(nb))["parser_digest"], "parser-1")
        self.assertEqual(restored.revision("DOC-1", "REV-B", key(nb))["source_hash"], "h-b")

    def test_deletion_keeps_history_as_tombstone(self):
        f = Fixture(self)
        ra, _ = f.commit("REV-A", doc(self.rows))
        sid = f.ledger.db.execute("SELECT source_id FROM occurrences WHERE revision_id='REV-A' AND local_id='P2'").fetchone()[0]
        rb, _ = f.commit("REV-B", doc(self.rows[:2]), ra)
        self.assertEqual(f.ledger.db.execute("SELECT status FROM sources WHERE source_id=?", (sid,)).fetchone()[0], "TOMBSTONE")
        self.assertIsNotNone(f.ledger.occurrence(sid, *ra))
        self.assertTrue(any(l["relation"] == "DELETED" for l in f.ledger.lineage_for("DOC-1")))

    def test_parser_change_is_separate_manifest_and_keeps_old_evidence(self):
        f = Fixture(self)
        a = doc(self.rows)
        ra, _ = f.commit("REV-A", a)
        renamed = [self.rows[0], ("Q1", "PARAGRAPH", self.rows[1][2], "S"), self.rows[2]]
        nb = doc(renamed)
        self.assertNotEqual(key(a), key(nb))
        p = f.ledger.preview("DOC-1", ("REV-A", key(nb)), nb, "h-x", ra)
        f.ledger.commit(p, nb, "h-x", parser_digest="parser-2")
        sid = f.ledger.db.execute("SELECT source_id FROM occurrences WHERE manifest_digest=? AND local_id='P1'", (key(a),)).fetchone()[0]
        self.assertEqual(f.ledger.occurrence(sid, "REV-A", key(a))["local_id"], "P1")
        self.assertEqual(f.ledger.occurrence(sid, "REV-A", key(nb))["local_id"], "Q1")
        self.assertEqual(f.ledger.db.execute("SELECT COUNT(*) FROM revisions").fetchone()[0], 2)
        self.assertEqual(f.ledger.revision("DOC-1", "REV-A", key(nb))["parser_digest"], "parser-2")

    def test_different_document_is_never_matched(self):
        f = Fixture(self)
        ra, _ = f.commit("REV-A", doc(self.rows), doc_id="DOC-1")
        nb = doc(self.rows)
        with self.assertRaises(Conflict):
            f.ledger.preview("DOC-2", ("REV-B", key(nb)), nb, "h", ra)

    def test_same_revision_with_different_source_hash_is_rejected(self):
        f = Fixture(self)
        a = doc(self.rows)
        f.commit("REV-A", a, source="hash-1")
        p = f.ledger.preview("DOC-1", ("REV-A", key(a)), a, "hash-2")
        with self.assertRaises(Conflict):
            f.ledger.commit(p, a, "hash-2")
        self.assertFalse(f.ledger.db.in_transaction)

    def test_rollback_leaves_no_partial_state(self):
        f = Fixture(self)
        ra, _ = f.commit("REV-A", doc(self.rows))
        nb = doc(self.rows, page_shift=1)
        p = f.ledger.preview("DOC-1", ("REV-B", key(nb)), nb, "h", ra)
        f.ledger.db.execute("UPDATE sources SET status='ACTIVE'")
        before = f.ledger.db.execute("SELECT COUNT(*) FROM lineage").fetchone()[0]
        with self.assertRaises(Conflict):
            f.ledger.commit(p, nb, "h", decisions={0: "revive:SRC-nope"})
        self.assertEqual(f.ledger.db.execute("SELECT COUNT(*) FROM lineage").fetchone()[0], before)
        self.assertFalse(f.ledger.db.in_transaction)


if __name__ == "__main__":
    unittest.main()
