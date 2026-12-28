import unittest

import ai_structured_output as output


class StrictScalarTests(unittest.TestCase):
    def test_overflow_and_surrogates_are_rejected(self):
        for raw, code in (
            ('{"n":1e999}', "NON_FINITE_NUMBER"),
            ('{"n":"\\ud800"}', "INVALID_UNICODE_SCALAR"),
            ('{"\\udfff":1}', "INVALID_UNICODE_SCALAR"),
        ):
            with self.subTest(raw=raw):
                with self.assertRaises(output.Reject) as caught:
                    output.parse_strict(raw)
                self.assertEqual(caught.exception.code, code)

    def test_valid_surrogate_pair_and_finite_number(self):
        value = output.parse_strict('{"s":"\\ud83d\\ude00","n":1e20}')
        self.assertEqual(value["s"], chr(0x1f600))
        self.assertEqual(value["n"], 1e20)

    def test_array_adapter_rejects_invalid_scalars(self):
        for raw in ('[{"n":1e999}]', '[{"s":"\\ud800"}]'):
            data, diagnostic = output.convert_json_array(raw, {})
            self.assertIsNone(data)
            self.assertEqual(diagnostic["code"], "ARRAY_UNPARSEABLE")

    def test_trailer_cannot_claim_complete_with_unprocessed_work(self):
        from test_ai_structured_output import IDENT, manifest, rec, jl
        import json
        lines = jl([rec(1)], trailer=False)
        trailer = {"type": "trailer", "returnedCount": 1, "complete": True,
                   "declaredUnprocessed": ["remaining"]}
        result = output.ingest(lines + (json.dumps(trailer) + "\n").encode(), manifest(1))
        self.assertFalse(result["streamComplete"])
        self.assertIn("TRAILER_DECLARED_INCOMPLETE", [d["code"] for d in result["diagnostics"]])

    def test_invalid_trailer_complete_is_rejected(self):
        from test_ai_structured_output import manifest, rec, jl
        import json
        trailer = {"type": "trailer", "returnedCount": 1, "complete": "true"}
        result = output.ingest(jl([rec(1)], trailer=False) + (json.dumps(trailer) + "\n").encode(), manifest(1))
        self.assertFalse(result["streamComplete"])
        self.assertIn("TRAILER_TYPE_MISMATCH", [d["code"] for d in result["diagnostics"]])
