"""SEC-013 gap tests: field states, version/lease checks, AST types, adapter, persistence, hand-off, scale."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import ai_structured_output as so
import ai_structured_output_store as st
import sys as _test_sys
from pathlib import Path as _TestPath
_test_sys.path.insert(0, str(_TestPath(__file__).resolve().parents[2] / "tests"))
from unit.test_ai_structured_output import IDENT, SRC, jl, manifest, rec


def reject(case, r, m=None):
    with case.assertRaises(so.Reject) as cm:
        so.check_obligation(r, m or manifest())
    return cm.exception


def with_effect(node):
    r = rec(1)
    r["requirements"][0]["effect"] = node
    return r


class FieldStateTests(unittest.TestCase):
    def test_states(self):
        self.assertEqual(so.field_state({}, "a"), "UNSPECIFIED")
        self.assertEqual(so.field_state({"a": None}, "a"), "NULL")
        for v in ("", [], {}):
            self.assertEqual(so.field_state({"a": v}, "a"), "EMPTY")
        self.assertEqual(so.field_state({"a": 0}, "a"), "VALUE")
        self.assertEqual(so.field_state({"a": False}, "a"), "VALUE")

    def test_disposition_distinguishes_three(self):
        base = dict(disposition="UNCERTAIN", requirements=[], reason="r")
        e = reject(self, rec(1, **base))
        self.assertEqual((e.code, e.detail), ("DISPOSITION_FIELD_MISSING", "UNCERTAIN:UNSPECIFIED"))
        e = reject(self, rec(1, questions=None, **base))
        self.assertEqual(e.detail, "UNCERTAIN:NULL")
        e = reject(self, rec(1, questions=[], **base))
        self.assertEqual(e.detail, "UNCERTAIN:EMPTY")
        so.check_obligation(rec(1, questions=["q"], **base), manifest())

    def test_sized_literal_keeps_width_and_sign(self):
        lit = {"op": "literal", "value": {"value": 5, "width": 4, "signed": False}}
        so.check_obligation(with_effect({"op": "eq", "args": [{"op": "symbol", "name": "x"}, lit]}), manifest())


class VersionTests(unittest.TestCase):
    def test_unknown_contract_version_rejected(self):
        m = {**manifest(), "contractVersion": "candidate-9"}
        ident = {**IDENT, "contractVersion": "candidate-9"}
        r = rec(1, **ident)
        self.assertEqual(reject(self, r, m).code, "UNKNOWN_CONTRACT_VERSION")
        raw = ("\n".join(json.dumps(x) for x in [{"type": "header", **ident}, r]) + "\n").encode()
        res = so.ingest(raw, m)
        self.assertFalse(res["headerValid"])
        self.assertIn("HEADER_UNKNOWN_CONTRACT_VERSION", {q["code"] for q in res["quarantined"]})

    def test_lease_generation_rechecked_at_commit(self):
        m = {**manifest(2), "leaseGeneration": 3}
        res = so.ingest(jl([rec(1), rec(2)]), m)
        cur = {"leaseGeneration": 3, "scopeDigest": IDENT["scopeDigest"], "inputDigest": IDENT["inputDigest"]}
        ok = st.commit_transaction(res, m, cur)
        self.assertTrue(ok["committed"])
        self.assertEqual(ok["obligationIds"], ["OBL-001", "OBL-002"])
        bad = st.commit_transaction(res, m, {**cur, "leaseGeneration": 4})
        self.assertFalse(bad["committed"])
        self.assertEqual(bad["obligationIds"], [])
        self.assertEqual(bad["problems"][0]["code"], "LEASE_GENERATION_STALE")
        scope = st.commit_transaction(res, m, {**cur, "scopeDigest": "sha256-new"})
        self.assertEqual(scope["problems"][0]["code"], "SCOPEDIGEST_CHANGED")
        self.assertFalse(st.commit_transaction(res, {**m, "leaseGeneration": None}, {**cur, "leaseGeneration": None}
                                               )["problems"])


class AstTypeTests(unittest.TestCase):
    def test_logic_operand_must_be_boolean(self):
        e = reject(self, with_effect({"op": "and", "args": [{"op": "literal", "value": 5},
                                                             {"op": "symbol", "name": "a"}]}))
        self.assertEqual(e.code, "AST_TYPE_MISMATCH")
        so.check_obligation(with_effect({"op": "and", "args": [
            {"op": "eq", "args": [{"op": "symbol", "name": "a"}, {"op": "literal", "value": 1}]},
            {"op": "symbol", "name": "b"}]}), manifest())

    def test_comparison_operand_must_be_value(self):
        inner = {"op": "eq", "args": [{"op": "symbol", "name": "a"}, {"op": "literal", "value": 1}]}
        e = reject(self, with_effect({"op": "eq", "args": [inner, {"op": "literal", "value": 1}]}))
        self.assertEqual(e.code, "AST_TYPE_MISMATCH")

    def test_order_rejects_bool_and_eq_mixed(self):
        t = {"op": "literal", "value": True}
        n = {"op": "literal", "value": 3}
        self.assertEqual(reject(self, with_effect({"op": "lt", "args": [t, n]})).code, "AST_TYPE_MISMATCH")
        self.assertEqual(reject(self, with_effect({"op": "eq", "args": [t, n]})).code, "AST_TYPE_MISMATCH")

    def test_nested_type_error_found(self):
        bad = {"op": "not", "args": [{"op": "literal", "value": 2}]}
        e = reject(self, with_effect({"op": "or", "args": [{"op": "symbol", "name": "a"}, bad]}))
        self.assertEqual((e.code, e.pointer), ("AST_TYPE_MISMATCH", "/requirements/0/effect/args/1/args/0"))

    def test_symbol_reference_checked_against_table(self):
        m = {**manifest(), "symbols": {"reset_active": "bool", "write_accept": "int"}}
        so.check_obligation(rec(1), m)
        r = rec(1)
        r["requirements"][0]["condition"] = {"op": "symbol", "name": "ghost"}
        self.assertEqual(reject(self, r, m).code, "AST_UNKNOWN_SYMBOL")
        r = rec(1)
        r["requirements"][0]["condition"] = {"op": "and", "args": [
            {"op": "symbol", "name": "reset_active"}, {"op": "symbol", "name": "write_accept"}]}
        self.assertEqual(reject(self, r, m).code, "AST_TYPE_MISMATCH")

    def test_unformalized_still_not_fabricated(self):
        r = rec(1)
        req = r["requirements"][0]
        del req["condition"], req["effect"]
        self.assertEqual(reject(self, r).code, "NO_FORMAL_OR_UNFORMALIZED")


class AdapterTests(unittest.TestCase):
    def test_provider_fields_isolated_in_metadata(self):
        prof = st.CapabilityProfile("codex", manual_file_output=True, provider_fields=("usage", "finish_reason"),
                                    strip_code_fence=True)
        r = rec(1, usage={"tokens": 5})
        text = "```json\n" + jl([r], trailer=False).decode() + "```"
        data, log, diags = st.normalize_output(prof, text, manifest(1))
        res = so.ingest(data, manifest(1))
        self.assertEqual(len(res["accepted"]), 1)
        self.assertEqual(res["accepted"][0]["record"]["metadata"]["provider"], {"usage": {"tokens": 5}})
        self.assertIn("CODE_FENCE_STRIPPED", [x["code"] for x in log])
        self.assertIn("FINISH_REASON_UNAVAILABLE", [d["code"] for d in diags])

    def test_unlisted_provider_field_still_rejected_and_nothing_added(self):
        prof = st.CapabilityProfile("p", provider_fields=("usage",), finish_reason_available=True)
        data, _, diags = st.normalize_output(prof, jl([rec(1, other=1)], trailer=False).decode(), manifest(1),
                                             finish_reason="length")
        res = so.ingest(data, manifest(1))
        self.assertEqual(res["accepted"], [])
        self.assertIn("UNKNOWN_FIELD", {q["code"] for q in res["quarantined"]})
        self.assertEqual(diags[0]["code"], "FINISH_REASON_ABNORMAL")
        self.assertEqual(data.count(b"\n"), 2)

    def test_array_requires_profile_permission_and_full_parse(self):
        text = json.dumps([rec(1)])
        data, log, _ = st.normalize_output(st.CapabilityProfile("p"), text, manifest(1))
        self.assertIsNone(data)
        data, log, _ = st.normalize_output(st.CapabilityProfile("p", accept_json_array=True), text, manifest(1))
        self.assertEqual(len(so.ingest(data, manifest(1))["accepted"]), 1)
        data, log, _ = st.normalize_output(st.CapabilityProfile("p", accept_json_array=True), text[:-5], manifest(1))
        self.assertIsNone(data)

    def test_restructure_is_separate_attempt(self):
        m = manifest(1)
        plan = st.plan_restructure("自由記述", m, "ATT-002")
        self.assertEqual(plan["manifest"]["attemptId"], "ATT-002")
        self.assertEqual(plan["parentAttemptId"], "ATT-001")
        self.assertEqual(plan["sourceOutputDigest"], st.sha256("自由記述"))
        self.assertFalse(plan["autoSend"])
        self.assertEqual(m["attemptId"], "ATT-001")
        with self.assertRaises(ValueError):
            st.plan_restructure("x", m, "ATT-001")
        res = so.ingest(jl([rec(1)]), plan["manifest"])
        self.assertFalse(res["headerValid"])


class StoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = st.ArtifactStore(self._tmp.name)

    def test_save_records_versions_and_digests(self):
        raw = jl([rec(1)])
        rid, result = self.store.ingest_and_save(raw, manifest(1), adapter_log=[{"code": "X"}])
        doc = self.store.load(rid)
        m = doc["meta"]
        self.assertEqual(m["outputDigest"], st.sha256(raw))
        self.assertEqual(m["inputDigest"], IDENT["inputDigest"])
        self.assertEqual(m["schemaDigest"], st.schema_digest())
        self.assertEqual((m["validatorVersion"], m["adapterVersion"]), (st.VALIDATOR_VERSION, st.ADAPTER_VERSION))
        self.assertTrue(m["acceptanceReason"])
        self.assertEqual(self.store.read_raw(m["outputDigest"]), raw)
        self.assertEqual(doc["result"]["counts"], result["counts"])

    def test_staging_immutable_and_resave_keeps_old(self):
        raw = jl([rec(1)])
        a, _ = self.store.ingest_and_save(raw, manifest(1))
        b, _ = self.store.ingest_and_save(raw, manifest(1))
        self.assertNotEqual(a, b)
        self.assertEqual(len(self.store.result_ids()), 2)
        digest = st.sha256(raw)
        path = Path(self._tmp.name) / "raw" / (digest + ".jsonl")
        path.write_bytes(b"tampered")
        with self.assertRaises(RuntimeError):
            self.store.stage(raw)
        history = (Path(self._tmp.name) / "history.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(history), 2)

    def test_unknown_version_rejected_on_load(self):
        rid, _ = self.store.ingest_and_save(jl([rec(1)]), manifest(1))
        p = Path(self._tmp.name) / "results" / (rid + ".json")
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["meta"]["contractVersion"] = "candidate-0"
        p.write_text(json.dumps(doc), encoding="utf-8")
        with self.assertRaises(st.UnknownVersion):
            self.store.load(rid)
        self.assertEqual(self.store.load(rid, check_version=False)["meta"]["contractVersion"], "candidate-0")

    def test_migration_keeps_original(self):
        rid, _ = self.store.ingest_and_save(jl([rec(1)]), manifest(1))
        p = Path(self._tmp.name) / "results" / (rid + ".json")
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["meta"]["contractVersion"] = "candidate-0"
        p.write_text(json.dumps(doc), encoding="utf-8")
        before = p.read_bytes()
        new = self.store.migrate(rid, "candidate-1", lambda d: d)
        self.assertEqual(p.read_bytes(), before)
        nm = self.store.load(new)["meta"]
        self.assertEqual((nm["contractVersion"], nm["supersedes"], nm["status"]), ("candidate-1", rid, "MIGRATED"))
        with self.assertRaises(st.UnknownVersion):
            self.store.migrate(rid, "candidate-9", lambda d: d)

    def test_stale_candidates_on_schema_change(self):
        rid, _ = self.store.ingest_and_save(jl([rec(1)]), manifest(1))
        self.assertEqual(self.store.stale_candidates(), [])
        out = self.store.stale_candidates(validator_version="ai_structured_output/2")
        self.assertEqual(out, [{"resultId": rid, "reasons": ["validatorVersion"], "status": "STALE_CANDIDATE"}])
        other = Path(self._tmp.name) / "other.schema.json"
        other.write_text("{}", encoding="utf-8")
        self.store.schema_path = other
        self.assertIn("schemaDigest", self.store.stale_candidates()[0]["reasons"])
        self.assertEqual(self.store.load(rid)["meta"]["status"], "CURRENT")


class HandoffTests(unittest.TestCase):
    def test_partial_acceptance_handoff(self):
        bad = rec(2)
        bad["requirements"][0]["evidence"] = []
        m = {**manifest(5), "leaseGeneration": 1}
        res = so.ingest(jl([rec(1), bad, rec(3)], trailer=False), m)
        cur = {"leaseGeneration": 1, "scopeDigest": IDENT["scopeDigest"], "inputDigest": IDENT["inputDigest"]}
        h = st.handoff(res, m, st.commit_transaction(res, m, cur))
        self.assertTrue(h["committed"])
        self.assertEqual([r["obligationId"] for r in h["sec018ReviewCandidates"]], ["OBL-001", "OBL-003"])
        self.assertTrue(all(r["reviewState"] == "PENDING" for r in h["sec018ReviewCandidates"]))
        self.assertEqual({r["obligationId"]: r["reason"] for r in h["sec027Residual"]},
                         {"OBL-002": "QUARANTINED", "OBL-004": "NOT_RETURNED", "OBL-005": "NOT_RETURNED"})
        codes = [d["code"] for d in h["sec012Diagnostics"]]
        self.assertIn("EVIDENCE_MISSING", codes)
        self.assertIn("TRAILER_MISSING_STREAM_INCOMPLETE", codes)

    def test_failed_commit_hands_off_nothing_for_review(self):
        m = {**manifest(2), "leaseGeneration": 1}
        res = so.ingest(jl([rec(1), rec(2)]), m)
        cur = {"leaseGeneration": 2, "scopeDigest": IDENT["scopeDigest"], "inputDigest": IDENT["inputDigest"]}
        h = st.handoff(res, m, st.commit_transaction(res, m, cur))
        self.assertFalse(h["committed"])
        self.assertEqual(h["sec018ReviewCandidates"], [])
        self.assertEqual(len(h["sec027Residual"]), 2)


class ScaleTests(unittest.TestCase):
    def test_scale_500_1000_2000_with_faults(self):
        # record count per "page" is not defined by the spec; sizes below are record counts, not pages.
        for n in (500, 1000, 2000):
            recs = [rec(i) for i in range(1, n + 1)]
            for i in range(0, n, 20):
                recs[i] = rec(i + 1, passId="WRONG")
            m = manifest(n + 10)
            raw = jl(recs)
            out = st.measure_ingest(raw, m)
            self.assertEqual(out["quarantinedLines"], n // 20)
            self.assertEqual(out["counts"]["accepted"], n - n // 20)
            self.assertEqual(out["requeueObligations"], n // 20 + 10)
            self.assertIn("python", out["environment"])
            print("scale", json.dumps({k: v for k, v in out.items() if k != "counts"}, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
