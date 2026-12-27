import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.expression_scope_candidate import evaluate_scoped_expression


class ExpressionScopeCandidateTest(unittest.TestCase):
    def evaluate(self, text, **changes):
        options = dict(source_kind="spec", language="sael-expr-v1",
                       expression_profile="P1", active_profile="P1")
        options.update(changes)
        return evaluate_scoped_expression(text, **options)

    def test_control_and_profile_boundaries(self):
        result = self.evaluate("a == 1", bindings={"a": {"type": "Int", "value": 1}})
        self.assertEqual((result["status"], result["value"]["value"]), ("value", True))
        for profile, code in ((None, "PROFILE_UNRESOLVED"), ("P2", "PROFILE_MISMATCH")):
            result = self.evaluate("a == 1", expression_profile=profile)
            self.assertEqual((result["status"], result["diagnostics"][0]["code"]), ("unknown", code))
            self.assertNotIn("value", result)
        result = self.evaluate("a == 1", language="systemverilog")
        self.assertEqual(result["diagnostics"][0]["code"], "LANGUAGE_VERSION")

    def test_later_syntax_and_bits_arithmetic(self):
        for text in ("a & b", "a[0]", "{a,b}", "a ? b : c"):
            with self.subTest(text=text):
                result = self.evaluate(text)
                self.assertEqual((result["status"], result["diagnostics"][0]["code"]),
                                 ("unsupported", "LATER_EXTENSION"))
        result = self.evaluate("8'hff + 1")
        self.assertEqual((result["status"], result["diagnostics"][0]["code"]),
                         ("unsupported", "BITS_ARITHMETIC"))

    def test_non_spec_sources_do_not_enter_parser(self):
        with patch("sael.core.expression_scope_candidate.expression_engine.evaluate_spec_expression",
                   side_effect=AssertionError("unexpected parse")):
            for kind, code in (("predicateText", "PREDICATE_TEXT_NOT_EXECUTED"),
                               ("rtl", "RTL_SEPARATE_PATH"), ("other", "SOURCE_KIND")):
                result = self.evaluate("a == 1", source_kind=kind)
                self.assertEqual(result["diagnostics"][0]["code"], code)
                self.assertNotIn("value", result)


if __name__ == "__main__":
    unittest.main()
