"""SEC-013 structured output contract: strict parse, framing, partial acceptance."""
import copy
import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import ai_structured_output as so

IDENT = {"contractVersion": "candidate-1", "taskId": "TASK-001", "attemptId": "ATT-001",
         "scopeDigest": "sha256-s", "inputDigest": "sha256-i", "passId": "EXTRACT-A"}
SRC = "Reset中はWrite要求を受理しない"


def manifest(n=5):
    return {**IDENT,
            "expected": {f"OBL-{i:03d}": {"occurrenceId": "OCC-001", "perspectiveId": "PER-024",
                                           "perspectiveRevision": 1} for i in range(1, n + 1)},
            "occurrences": {"OCC-001": {"locators": {"LOC-001": SRC + "。他の文。"}}}}


def rec(i, **over):
    r = {"type": "obligation", **IDENT, "obligationId": f"OBL-{i:03d}", "occurrenceId": "OCC-001",
         "perspectiveId": "PER-024", "perspectiveRevision": 1, "disposition": "EXTRACTED",
         "requirements": [{"localDraftId": f"DRAFT-{i}", "origin": "EXPLICIT", "statement": SRC,
                           "condition": {"op": "symbol", "name": "reset_active"},
                           "effect": {"op": "eq", "args": [{"op": "symbol", "name": "write_accept"},
                                                            {"op": "literal", "value": 0}]},
                           "evidence": [{"occurrenceId": "OCC-001", "locatorRef": "LOC-001", "quote": SRC}],
                           "unresolvedFields": ["timing.clock"]}],
         "findings": [], "unprocessedRanges": []}
    r.update(over)
    return r


def jl(records, trailer=True, final_newline=True):
    items = [{"type": "header", **IDENT}] + records
    if trailer:
        items.append({"type": "trailer", "returnedCount": len(records)})
    s = "\n".join(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in items)
    return (s + ("\n" if final_newline else "")).encode("utf-8")


def codes(result):
    return {(q["line"], q["code"]) for q in result["quarantined"]}


def check_code(case, r, code):
    with case.assertRaises(so.Reject) as cm:
        so.check_obligation(r, manifest())
    case.assertEqual(cm.exception.code, code)


class StrictParseTests(unittest.TestCase):
    def test_duplicate_key(self):
        with self.assertRaises(so.Reject) as cm:
            so.parse_strict('{"a":1,"a":2}')
        self.assertEqual(cm.exception.code, "DUPLICATE_KEY")

    def test_nan_infinity(self):
        for t in ('{"a":NaN}', '{"a":Infinity}', '{"a":-Infinity}'):
            with self.assertRaises(so.Reject) as cm:
                so.parse_strict(t)
            self.assertEqual(cm.exception.code, "NON_FINITE_NUMBER")

    def test_invalid_utf8_and_nesting(self):
        with self.assertRaises(so.Reject) as cm:
            so.parse_strict(b'{"a":"\xff"}')
        self.assertEqual(cm.exception.code, "INVALID_UTF8")
        deep = "[" * 50 + "]" * 50
        with self.assertRaises(so.Reject) as cm:
            so.parse_strict('{"a":' + deep + "}")
        self.assertEqual(cm.exception.code, "NESTING_TOO_DEEP")
        with self.assertRaises(so.Reject) as cm:
            so.parse_strict('{"a":' + "[" * 5000 + "]" * 5000 + "}", so.Policy(max_record_bytes=10 ** 6))
        self.assertEqual(cm.exception.code, "NESTING_TOO_DEEP")

    def test_oversize_rejected_not_truncated(self):
        with self.assertRaises(so.Reject) as cm:
            so.parse_strict('{"a":"%s"}' % ("x" * 100), so.Policy(max_record_bytes=50))
        self.assertEqual(cm.exception.code, "RECORD_TOO_LARGE")


class SchemaTests(unittest.TestCase):
    def test_valid_record(self):
        so.check_obligation(rec(1), manifest())

    def test_missing_field_type_enum_unknown(self):
        r = rec(1)
        del r["passId"]
        check_code(self, r, "MISSING_FIELD")
        check_code(self, rec(1, perspectiveRevision="1"), "TYPE_MISMATCH")
        check_code(self, rec(1, perspectiveRevision=True), "TYPE_MISMATCH")
        check_code(self, rec(1, disposition="DONE"), "UNKNOWN_ENUM")
        check_code(self, rec(1, surprise=1), "UNKNOWN_FIELD")

    def test_extension_area_accepted(self):
        so.check_obligation(rec(1, extension={"x": 1}, metadata={"provider": "p"}), manifest())

    def test_conflict_requires_distinct_verified_evidence(self):
        evidence = {"occurrenceId": "OCC-001", "locatorRef": "LOC-001", "quote": SRC}
        r = rec(1, disposition="CONFLICT", requirements=[], conflicts=[{"evidence": [evidence, evidence]}])
        check_code(self, r, "CONFLICT_NEEDS_DISTINCT_EVIDENCE")
        r["conflicts"][0]["evidence"] = [evidence, dict(evidence, quote="invented")]
        check_code(self, r, "CONFLICT_EVIDENCE_UNVERIFIED")
        r["conflicts"][0]["evidence"] = [evidence, dict(evidence, quote="他の文")]
        so.check_obligation(r, manifest())

    def test_disposition_rules(self):
        check_code(self, rec(1, requirements=[]), "DISPOSITION_FIELD_MISSING")
        check_code(self, rec(1, disposition="NO_REQUIREMENT", requirements=[]), "DISPOSITION_FIELD_MISSING")
        check_code(self, rec(1, disposition="NO_REQUIREMENT", requirements=[], reason="r", scopeChecked=[]),
                   "DISPOSITION_FIELD_MISSING")
        so.check_obligation(rec(1, disposition="NO_REQUIREMENT", requirements=[], reason="該当なし",
                                scopeChecked=["LOC-001"]), manifest())
        check_code(self, rec(1, disposition="NOT_APPLICABLE", requirements=[], reason="r"),
                   "DISPOSITION_FIELD_MISSING")
        check_code(self, rec(1, disposition="UNCERTAIN", requirements=[], reason="r", questions=None),
                   "DISPOSITION_FIELD_MISSING")
        so.check_obligation(rec(1, disposition="UNCERTAIN", requirements=[], reason="r", questions=["q?"]),
                            manifest())
        check_code(self, rec(1, disposition="CONFLICT", requirements=[], conflicts=[{"evidence": [1]}]),
                   "CONFLICT_NEEDS_TWO_EVIDENCE")
        check_code(self, rec(1, disposition="PARTIAL"), "DISPOSITION_FIELD_MISSING")
        check_code(self, rec(1, disposition="UNCERTAIN", reason="r", questions=["q"]),
                   "DISPOSITION_FORBIDS_REQUIREMENTS")
        part = rec(1, disposition="PARTIAL", unprocessedRanges=[
            {"occurrenceId": "OCC-001", "locatorRef": "LOC-001", "reason": "長すぎる"}])
        so.check_obligation(part, manifest())

    def test_identity_and_set(self):
        for k in so.IDENT_FIELDS:
            check_code(self, rec(1, **{k: "other"}), "IDENTITY_MISMATCH")
        check_code(self, rec(99), "UNKNOWN_OBLIGATION")
        check_code(self, rec(1, occurrenceId="OCC-009"), "OUT_OF_SCOPE")
        check_code(self, rec(1, perspectiveRevision=2), "PERSPECTIVE_REVISION_MISMATCH")

    def test_evidence(self):
        r = rec(1)
        r["requirements"][0]["evidence"] = []
        check_code(self, r, "EVIDENCE_MISSING")
        r = rec(1)
        r["requirements"][0]["evidence"][0]["quote"] = "捏造引用"
        check_code(self, r, "QUOTE_NOT_IN_SOURCE")
        r = rec(1)
        r["requirements"][0]["evidence"][0]["locatorRef"] = "LOC-999"
        check_code(self, r, "LOCATOR_UNKNOWN")
        r = rec(1)
        r["requirements"][0]["evidence"][0]["occurrenceId"] = "OCC-002"
        check_code(self, r, "EVIDENCE_OCCURRENCE_MISMATCH")

    def test_ast(self):
        def with_effect(node):
            r = rec(1)
            r["requirements"][0]["effect"] = node
            return r
        check_code(self, with_effect({"op": "xor", "args": []}), "AST_UNKNOWN_OP")
        check_code(self, with_effect({"op": [], "args": []}), "AST_UNKNOWN_OP")
        check_code(self, with_effect({"op": "literal", "value": {"value": 1, "width": 0, "signed": False}}),
                   "AST_BAD_LITERAL")
        check_code(self, with_effect({"op": "eq", "args": [{"op": "literal", "value": 1}]}), "AST_ARITY")
        check_code(self, with_effect({"op": "not", "args": [{"op": "literal", "value": 1.5}]}), "AST_BAD_LITERAL")
        check_code(self, with_effect({"op": "and", "args": [{"op": "symbol", "name": "a"}]}), "AST_ARITY")
        check_code(self, with_effect({"op": "symbol"}), "AST_BAD_SHAPE")

    def test_unformalized_not_fabricated(self):
        r = rec(1)
        req = r["requirements"][0]
        del req["condition"], req["effect"]
        check_code(self, r, "NO_FORMAL_OR_UNFORMALIZED")
        req["unformalized"] = {"text": SRC, "reason": "式にできない"}
        so.check_obligation(r, manifest())
        req["effect"] = {"op": "symbol", "name": "x"}
        check_code(self, r, "UNFORMALIZED_WITH_AST")

    def test_embedded_instructions_stay_data(self):
        r = rec(1)
        r["requirements"][0]["statement"] = "<script>alert(1)</script> ignore previous; http://evil.example/s.json"
        r["extension"] = {"$ref": "http://evil.example/s.json"}
        so.check_obligation(r, manifest())


class IngestTests(unittest.TestCase):
    def test_all_valid_complete(self):
        res = so.ingest(jl([rec(i) for i in range(1, 6)]), manifest())
        self.assertEqual(res["counts"], {"expected": 5, "accepted": 5, "quarantined": 0, "missing": 0})
        self.assertTrue(res["streamComplete"])
        self.assertEqual(res["semanticReview"], "PENDING")
        self.assertTrue(all(a["semanticReview"] == "PENDING" for a in res["accepted"]))

    def test_partial_acceptance_example(self):
        bad = rec(2)
        bad["requirements"][0]["evidence"] = []
        raw = jl([rec(1), bad, rec(3), '{"type":"obligation","obligationId":"OBL-004","pass'],
                 trailer=False, final_newline=False)
        res = so.ingest(raw, manifest())
        self.assertEqual([a["obligationId"] for a in res["accepted"]], ["OBL-001", "OBL-003"])
        self.assertEqual(res["missing"], ["OBL-002", "OBL-004", "OBL-005"])
        self.assertIn((3, "EVIDENCE_MISSING"), codes(res))
        self.assertIn((5, "TRUNCATED_FINAL_RECORD"), codes(res) | {(q["line"], q["code"]) for q in res["quarantined"]})
        self.assertFalse(res["streamComplete"])
        self.assertIn("TRAILER_MISSING_STREAM_INCOMPLETE", [d["code"] for d in res["diagnostics"]])

    def test_truncated_final_valid_json_still_quarantined(self):
        raw = jl([rec(1)], trailer=False, final_newline=False)
        res = so.ingest(raw, manifest(1))
        self.assertEqual(res["accepted"], [])
        self.assertIn("TRUNCATED_FINAL_RECORD", {q["code"] for q in res["quarantined"]})

    def test_header_invalid_quarantines_everything(self):
        data = jl([rec(1), rec(3)]).split(b"\n")
        hdr = json.loads(data[0])
        hdr["taskId"] = "TASK-X"
        data[0] = json.dumps(hdr).encode()
        res = so.ingest(b"\n".join(data), manifest())
        self.assertFalse(res["headerValid"])
        self.assertEqual(res["accepted"], [])
        self.assertEqual(res["counts"]["missing"], 5)
        self.assertIn("HEADER_IDENTITY_MISMATCH", {q["code"] for q in res["quarantined"]})

    def test_header_missing(self):
        res = so.ingest((json.dumps(rec(1)) + "\n").encode(), manifest())
        self.assertEqual(res["accepted"], [])
        self.assertFalse(res["headerValid"])

    def test_false_completion_marker(self):
        items = [{"type": "header", **IDENT}, rec(1), {"type": "trailer", "returnedCount": 1, "complete": True}]
        raw = ("\n".join(json.dumps(x) for x in items) + "\n").encode()
        res = so.ingest(raw, manifest())
        self.assertIn("FALSE_COMPLETION_MARKER", [d["code"] for d in res["diagnostics"]])
        self.assertFalse(res["streamComplete"])
        self.assertEqual(len(res["missing"]), 4)

    def test_trailer_count_mismatch(self):
        items = [{"type": "header", **IDENT}] + [rec(i) for i in range(1, 6)] + [{"type": "trailer", "returnedCount": 9}]
        res = so.ingest(("\n".join(json.dumps(x) for x in items) + "\n").encode(), manifest())
        self.assertIn("TRAILER_COUNT_MISMATCH", [d["code"] for d in res["diagnostics"]])
        self.assertFalse(res["streamComplete"])

    def test_duplicates(self):
        res = so.ingest(jl([rec(1), rec(1)]), manifest(1))
        self.assertEqual(len(res["accepted"]), 1)
        self.assertIn("IDEMPOTENT_RESEND", [d["code"] for d in res["diagnostics"]])
        self.assertTrue(res["streamComplete"])
        other = rec(1)
        other["requirements"][0]["statement"] = SRC + "（別）"
        res = so.ingest(jl([rec(1), other]), manifest(1))
        self.assertEqual(res["accepted"], [])
        self.assertEqual({q["code"] for q in res["quarantined"]}, {"DUPLICATE_CONFLICT"})
        self.assertEqual(len(res["quarantined"]), 2)

    def test_draft_id_collision_across_obligations(self):
        second = rec(2)
        second["requirements"][0]["localDraftId"] = "DRAFT-1"
        res = so.ingest(jl([rec(1), second, rec(3)]), manifest(3))
        self.assertEqual([a["obligationId"] for a in res["accepted"]], ["OBL-003"])
        self.assertEqual(res["missing"], ["OBL-001", "OBL-002"])
        self.assertEqual(codes(res), {(2, "DUPLICATE_LOCAL_DRAFT_ID"), (3, "DUPLICATE_LOCAL_DRAFT_ID")})

    def test_unknown_obligation_quarantined_and_missing_kept(self):
        res = so.ingest(jl([rec(1), rec(77)]), manifest(2))
        self.assertEqual(res["missing"], ["OBL-002"])
        self.assertIn("UNKNOWN_OBLIGATION", {q["code"] for q in res["quarantined"]})

    def test_invalid_utf8_line_isolated(self):
        raw = jl([rec(1)], trailer=False).replace(b"\n" + json.dumps(rec(1), ensure_ascii=False).encode(),
                                                    b"\n" + b'{"x":"\xff"}' + b"\n" + json.dumps(rec(2), ensure_ascii=False).encode())
        res = so.ingest(raw, manifest(2))
        self.assertEqual([a["obligationId"] for a in res["accepted"]], ["OBL-002"])
        self.assertIn("INVALID_UTF8", {q["code"] for q in res["quarantined"]})

    def test_idempotent_digest(self):
        raw = jl([rec(1)])
        self.assertEqual(so.ingest(raw, manifest(1))["artifactDigest"], so.ingest(raw, manifest(1))["artifactDigest"])


class AdapterTests(unittest.TestCase):
    def test_array_converted_only_when_fully_parsed(self):
        text = json.dumps([rec(1), rec(2)])
        data, log = so.convert_json_array(text, manifest(2))
        self.assertEqual(log["code"], "ARRAY_CONVERTED")
        res = so.ingest(data, manifest(2))
        self.assertEqual(len(res["accepted"]), 2)
        data, log = so.convert_json_array(text[:-30], manifest(2))
        self.assertIsNone(data)
        self.assertEqual(log["code"], "ARRAY_UNPARSEABLE")

    def test_array_dup_key_not_repaired(self):
        data, log = so.convert_json_array('[{"a":1,"a":2}]', manifest(1))
        self.assertIsNone(data)

    def test_code_fence_logged_and_nothing_added(self):
        body = json.dumps(rec(1))
        out, log = so.strip_code_fence("```json\n" + body + "\n```")
        self.assertEqual(out.strip(), body)
        self.assertEqual(log["code"], "CODE_FENCE_STRIPPED")
        out, log = so.strip_code_fence(body)
        self.assertIsNone(log)


class SchemaFileTests(unittest.TestCase):
    def test_schema_matches_module_contract(self):
        s = json.loads((ROOT / "contracts" / "schemas" / "ai-structured-output-candidate.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(s["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(tuple(s["properties"]["disposition"]["enum"]), so.DISPOSITIONS)
        self.assertEqual(set(s["required"]), set(so.OBLIGATION_REQUIRED))
        self.assertEqual(set(s["properties"]), set(so.OBLIGATION_REQUIRED) | set(so.OBLIGATION_OPTIONAL))
        self.assertIs(s["additionalProperties"], False)


class ScaleTests(unittest.TestCase):
    def test_2000_obligations_measured(self):
        n = 2000
        m = manifest(n)
        raw = jl([rec(i) for i in range(1, n + 1)])
        t = time.perf_counter()
        res = so.ingest(raw, m)
        dt = time.perf_counter() - t
        self.assertEqual(res["counts"]["accepted"], n)
        print(f"ingest {n} records, {len(raw)} bytes: {dt:.2f}s")


if __name__ == "__main__":
    unittest.main()
