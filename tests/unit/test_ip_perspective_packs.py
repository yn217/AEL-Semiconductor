from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import ip_perspective_packs as ipp

COMMON = [f"PER-{i:03d}" for i in range(1, 31)]


def scope(sid, kinds, n=100, profiles=(), status="confirmed"):
    return {"scopeId": sid, "ipKinds": list(kinds), "profiles": list(profiles), "status": status,
            "occurrences": [f"{sid}-{i}" for i in range(n)]}


class PackRegistry(unittest.TestCase):
    def setUp(self):
        self.packs = ipp.load_packs()

    def test_ten_packs_eight_perspectives_unique(self):
        self.assertEqual(len(self.packs), 10)
        self.assertEqual(ipp.validate_packs(self.packs, perspectives_per_pack=8), [])
        ids = [p["id"] for k in self.packs.values() for p in k["perspectives"]]
        self.assertEqual((len(ids), len(set(ids))), (80, 80))
        self.assertTrue(all(isinstance(p["revision"], int) for p in self.packs.values()))

    def test_invalid_packs_rejected(self):
        bad = deepcopy(self.packs)
        bad["IP-DMA"]["perspectives"][0]["id"] = "FIFO-01"
        bad["IP-DMA"]["script"] = "rm -rf"
        bad["IP-CSR"]["revision"] = 0
        bad["IP-AXI"]["extends"] = ["IP-NONE"]
        bad["IP-NOC"]["perspectives"][0]["url"] = "http://x"
        text = "\n".join(ipp.validate_packs(bad))
        for needle in ("duplicate id", "unsupported keys ['script']", "IP-CSR: revision", "unknown dependency", "['url']"):
            self.assertIn(needle, text)


class Applicability(unittest.TestCase):
    def setUp(self):
        self.packs = ipp.load_packs()

    def rows(self, s):
        return ipp.scope_plan(s, self.packs, COMMON)

    def test_fifo_sync_async_difference_and_exclusion_ledger(self):
        sync_rows, sync_ex = self.rows(scope("S", ["fifo"], profiles=["sync"]))
        async_rows, async_ex = self.rows(scope("S", ["fifo"], profiles=["async"]))
        self.assertEqual((len(sync_rows), len(async_rows)), (37, 38))
        self.assertEqual([e["perspectiveId"] for e in sync_ex], ["FIFO-08"])
        self.assertEqual(sync_ex[0]["approval"], "pending")
        self.assertEqual(async_ex, [])

    def test_unknown_profile_stays_undetermined_not_excluded(self):
        rows, ex = self.rows(scope("S", ["fifo"]))
        self.assertEqual(ex, [])
        self.assertEqual([r["state"] for r in rows if r["perspectiveId"] == "FIFO-08"], ["undetermined"])

    def test_issue_example_3800(self):
        s = scope("S", ["fifo"], n=100, profiles=["sync", "async"])
        self.assertEqual(ipp.obligation_count([s], self.packs, COMMON), 3800)
        self.assertEqual(sum(1 for _ in ipp.iter_obligations([s], self.packs, COMMON)), 3800)

    def test_dma_axi_cdc_keeps_common_and_all_packs(self):
        rows, _ = self.rows(scope("S", ["dma", "axi", "cdc"]))
        packs = {r["packId"] for r in rows}
        self.assertEqual(packs, {"COMMON", "IP-DMA", "IP-AXI", "IP-CDC"})
        self.assertEqual(len(rows), 30 + 24)

    def test_same_question_in_two_packs_not_merged(self):
        rows, _ = self.rows(scope("S", ["dma", "axi"]))
        keys = [(r["packId"], r["perspectiveId"]) for r in rows]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn(("IP-DMA", "DMA-04"), keys)
        self.assertIn(("IP-AXI", "AXI-02"), keys)

    def test_issue_detection(self):
        scopes = [scope("A", []), scope("B", ["fifo", "cdc"]), scope("C", ["gpu"]),
                  scope("D", ["fifo"], status="ai_candidate")]
        found = {(i["scopeId"], i["issue"]) for i in ipp.scope_issues(scopes, self.packs, ["A", "E"])}
        self.assertEqual(found, {("A", "unattributed"), ("B", "multi_attribution"), ("C", "unsupported_ip"),
                                 ("D", "unconfirmed"), ("E", "not_in_manifest")})

    def test_unconfirmed_scope_only_gets_common_and_is_reported(self):
        rows, _ = self.rows(scope("D", ["fifo"], status="ai_candidate"))
        self.assertEqual({r["packId"] for r in rows}, {"COMMON"})

    def test_requirement_count_not_duplicated_by_perspectives(self):
        s = scope("S", ["fifo"], n=100, profiles=["sync"])
        self.assertEqual(ipp.requirement_count([s]), 100)
        self.assertGreater(ipp.obligation_count([s], self.packs, COMMON), 100)
        shared = dict(scope("T", ["axi"], n=0), occurrences=s["occurrences"])
        self.assertEqual(ipp.requirement_count([s, shared]), 100)

    def test_disabled_pack_removes_obligations(self):
        packs = deepcopy(self.packs)
        packs["IP-FIFO"]["enabled"] = False
        rows, _ = ipp.scope_plan(scope("S", ["fifo"], profiles=["sync"]), packs, COMMON)
        self.assertEqual(len(rows), 30)
        self.assertEqual(ipp.scope_issues([scope("S", ["fifo"])], packs)[0]["issue"], "unsupported_ip")


class Summary(unittest.TestCase):
    def test_unprocessed_and_filter_keeps_denominator(self):
        packs = ipp.load_packs()
        s = scope("S", ["fifo"], n=10, profiles=["sync"])
        results = {("S", "S-0", "IP-FIFO", 1, "FIFO-02"): "uncertain",
                   ("S", "S-1", "IP-FIFO", 1, "FIFO-02"): "contradiction",
                   ("S", "S-2", "IP-FIFO", 1, "FIFO-02"): "unapproved"}
        full = ipp.summarize([s], packs, COMMON, results)
        part = ipp.summarize([s], packs, COMMON, results, perspective_filter={"FIFO-02"})
        self.assertEqual(full["totalObligations"], part["totalObligations"])
        row = part["rows"][0]
        self.assertEqual((row["total"], row["unprocessed"], row["uncertain"], row["contradiction"], row["unapproved"]),
                         (10, 7, 1, 1, 1))
        self.assertEqual(len(part["rows"]), 1)


class ChangePreview(unittest.TestCase):
    def setUp(self):
        self.old = ipp.load_packs()
        self.scopes = [scope("S", ["fifo"], n=10, profiles=["sync", "async"])]

    def test_add_disable_and_revision(self):
        new = deepcopy(self.old)
        new["IP-FIFO"]["perspectives"].append({"id": "FIFO-09", "question": "x", "requiredEvidence": ["sourceLocator"]})
        self.assertEqual(ipp.change_preview(self.old, new, self.scopes, COMMON, "add")["added"], 10)
        off = deepcopy(self.old)
        off["IP-FIFO"]["enabled"] = False
        self.assertEqual(ipp.change_preview(self.old, off, self.scopes, COMMON, "off")["removed"], 80)
        rev = deepcopy(self.old)
        rev["IP-FIFO"]["revision"] = 2
        rev["IP-FIFO"]["perspectives"][0]["question"] = "changed"
        p = ipp.change_preview(self.old, rev, self.scopes, COMMON, "rev")
        self.assertEqual((p["added"], p["removed"], p["revisionOnlyReusable"], p["needsReanalysis"]), (0, 0, 70, 10))
        self.assertFalse(p["oldRevisionsPreserved"])
        self.assertEqual(p["approval"], "pending")
        self.assertEqual(self.old["IP-FIFO"]["revision"], 1)


class History(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "history.json"
        self.old = ipp.load_packs()
        self.scopes = [scope("S", ["fifo"], n=10, profiles=["sync", "async"])]
        self.rev = deepcopy(self.old)
        self.rev["IP-FIFO"]["revision"] = 2
        self.rev["IP-FIFO"]["perspectives"][0]["question"] = "changed"

    def test_propose_approve_keeps_old_revision(self):
        h = ipp.PackHistory(self.path)
        entry = h.propose(self.old, self.rev, self.scopes, COMMON, "tighten FIFO-01")
        self.assertTrue(entry["preview"]["oldRevisionsPreserved"])
        self.assertEqual(entry["status"], "pending")
        h.decide(entry["changeId"], "yn217", True, self.rev)
        again = ipp.PackHistory(self.path)
        fifo = [(r["revision"], r["snapshot"]["perspectives"][0]["question"]) for r in again.data["revisions"] if r["packId"] == "IP-FIFO"]
        self.assertEqual(len(fifo), 2)
        self.assertNotEqual(fifo[0][1], "changed")
        self.assertEqual(fifo[1], (2, "changed"))
        self.assertEqual(again.data["changes"][0]["decidedBy"], "yn217")

    def test_errors(self):
        h = ipp.PackHistory(self.path)
        with self.assertRaises(ValueError):
            h.propose(self.old, self.rev, self.scopes, COMMON, " ")
        e = h.propose(self.old, self.rev, self.scopes, COMMON, "r")
        with self.assertRaises(ValueError):
            h.decide(e["changeId"], "", True, self.rev)
        h.decide(e["changeId"], "yn217", False)
        self.assertEqual(h.data["changes"][0]["status"], "rejected")
        with self.assertRaises(ValueError):
            h.decide(e["changeId"], "yn217", True, self.rev)
        silent = deepcopy(self.old)
        silent["IP-FIFO"]["perspectives"][0]["question"] = "silent edit"
        with self.assertRaises(ValueError):
            h.record(silent)

    def test_approval_is_bound_to_proposal_and_failed_approval_stays_pending(self):
        history = ipp.PackHistory(self.path)
        entry = history.propose(self.old, self.rev, self.scopes, COMMON, 'review')
        changed = deepcopy(self.rev)
        changed['IP-FIFO']['perspectives'][0]['question'] = 'unreviewed change'
        for candidate in (None, changed):
            with self.assertRaises(ValueError):
                history.decide(entry['changeId'], 'reviewer', True, candidate)
            self.assertEqual(entry['status'], 'pending')
            self.assertEqual(ipp.PackHistory(self.path).data['changes'][0]['status'], 'pending')
        history.decide(entry['changeId'], 'reviewer', True, self.rev)


class ContractAndManifest(unittest.TestCase):
    def setUp(self):
        self.packs = ipp.load_packs()

    def test_source_positive_examples_protocol_version(self):
        packs = deepcopy(self.packs)
        packs["IP-AXI"]["protocolVersion"] = "AXI4"
        packs["IP-AXI"]["source"] = "issue #603"
        packs["IP-AXI"]["perspectives"][0].update(source="issue #603 s2", positiveExamples=["ok"])
        self.assertEqual(ipp.validate_packs(packs), [])
        packs["IP-AXI"]["source"] = ""
        packs["IP-AXI"]["perspectives"][0]["positiveExamples"] = "ok"
        text = "\n".join(ipp.validate_packs(packs))
        self.assertIn("source must be", text)
        self.assertIn("positiveExamples must be a list", text)

    def test_interface_adds_pack_and_unpinned_version_reported(self):
        s = dict(scope("D", ["dma"]), interfaces=[{"name": "m_axi", "kind": "axi"}, {"name": "x", "kind": "gpu"}])
        rows, _ = ipp.scope_plan(s, self.packs, COMMON)
        self.assertEqual({r["packId"] for r in rows}, {"COMMON", "IP-DMA", "IP-AXI"})
        found = {(i["issue"], i["interface"]) for i in ipp.scope_issues([s], self.packs) if "interface" in i}
        self.assertEqual(found, {("protocol_version_unpinned", "m_axi"), ("unsupported_interface", "x")})

    def test_equivalence_needs_approval(self):
        members = [["IP-DMA", "DMA-04"], ["IP-AXI", "AXI-02"]]
        base = dict(scope("D", ["dma", "axi"]))
        unapproved = dict(base, equivalences=[{"members": members, "reason": "same"}])
        self.assertEqual(len(ipp.scope_plan(unapproved, self.packs, COMMON)[0]), 46)
        approved = dict(base, equivalences=[{"members": members, "reason": "same", "approvedBy": "yn217"}])
        rows, _ = ipp.scope_plan(approved, self.packs, COMMON)
        self.assertEqual(len(rows), 45)
        merged = [r for r in rows if r.get("mergedFrom")]
        self.assertEqual((merged[0]["perspectiveId"], merged[0]["mergedFrom"]), ("DMA-04", [["IP-AXI", "AXI-02"]]))

    def test_equivalence_cannot_remove_unrelated_or_overlapping_obligations(self):
        base = scope("D", ["dma", "axi"])
        group = dict(approvedBy="reviewer", reason="same question")
        for groups in ([dict(group, members=[["IP-DMA", "missing"], ["IP-AXI", "AXI-02"]])],
                       [dict(group, members=[["IP-DMA", "DMA-04"], ["IP-AXI", "AXI-02"]]),
                        dict(group, members=[["IP-AXI", "AXI-02"], ["IP-DMA", "DMA-05"]])]):
            with self.assertRaises(ValueError):
                ipp.scope_plan(dict(base, equivalences=groups), self.packs, COMMON)

    def test_manifest_roundtrip_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "m.json"
            good = {"scopes": [dict(scope("TOP", ["dma"], n=2), confirmedBy="yn217"),
                               dict(scope("CH", ["fifo"], n=2), confirmedBy="yn217", parent="TOP")]}
            ipp.save_manifest(path, good, self.packs)
            loaded = ipp.load_manifest(path, self.packs)
            self.assertEqual(loaded, json.loads(json.dumps(good)))
            self.assertEqual(ipp.scope_tree(loaded), {"TOP": ["CH"], "CH": []})
            bad = {"scopes": [scope("A", ["dma"], n=1), dict(scope("A", ["fifo"], n=1), parent="Z",
                   equivalences=[{"members": [["a", "b"]]}], status="weird")]}
            with self.assertRaises(ValueError) as cm:
                ipp.save_manifest(path, bad, self.packs)
            for needle in ("confirmed scope needs confirmedBy", "duplicate", "unknown parent", "equivalence needs", "status must"):
                self.assertIn(needle, str(cm.exception))


class Fixtures(unittest.TestCase):
    def test_undefined_candidates_preserved(self):
        packs = ipp.load_packs()
        ids = {p["id"] for k in packs.values() for p in k["perspectives"]}
        cases = json.loads((ROOT / "tests/contracts/ip-pack-fixtures.json").read_text("utf8"))["cases"]
        self.assertEqual(len(cases), 9)
        for c in cases:
            self.assertIn(c["perspectiveId"], ids)
            rows, _ = ipp.scope_plan(scope("S", [c["ipKind"]], profiles=["sync"]), packs, COMMON)
            self.assertIn(c["perspectiveId"], [r["perspectiveId"] for r in rows], c["id"])
            self.assertTrue(c["text"].strip() and c["decided"].strip() and c["text"] != c["decided"])
            undecided = {"classification": "project_text", "sourceLocator": c["id"], "answer": c["answer"]}
            self.assertEqual(ipp.classify_result(undecided), c["expected"], c["id"])
            decided = dict(undecided, answer=c["decided"])
            self.assertEqual(ipp.classify_result(decided), "explicit_project_text", c["id"])
            self.assertEqual(ipp.classify_result(dict(decided, classification="ai")), "undetermined_candidate")

    def test_no_explicit_without_locator_or_class(self):
        self.assertEqual(ipp.classify_result({"classification": "project_text", "answer": "a"}), "undetermined_candidate")
        self.assertEqual(ipp.classify_result({"classification": "ai", "answer": "a", "sourceLocator": "x"}), "undetermined_candidate")
        self.assertEqual(ipp.classify_result({"classification": "standard", "answer": "a", "sourceLocator": "x"}), "explicit_standard")


if __name__ == "__main__":
    unittest.main()
