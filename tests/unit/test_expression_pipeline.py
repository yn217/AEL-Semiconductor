import unittest
from unittest.mock import patch
from sael.core import expression_engine as engine


class ExpressionPipelineTests(unittest.TestCase):
    def test_type_errors_in_later_branch_precede_unsupported_operations(self):
        stages = []
        with patch.object(engine.expr_eval, 'evaluate', side_effect=AssertionError('evaluated')):
            result = engine.evaluate_spec_expression('mystery(1) || (1 && true)', stage_log=stages)
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['diagnostics'][0]['code'], 'NOT_BOOL')
        self.assertNotIn('evaluate', stages)
        result = engine.evaluate_spec_expression('mystery(1)')
        self.assertEqual((result['status'], result['stage']), ('unsupported', 'operations'))

    def test_order_and_dependencies(self):
        stages = []
        result = engine.evaluate_spec_expression("1 == 1", stage_log=stages)
        self.assertEqual(stages, ["lex", "parse", "scope", "typecheck", "operations",
                                  "dependencies", "evaluate", "diagnostics"])
        self.assertEqual(result["status"], "value")

    def test_invalid_branch_never_evaluated(self):
        stages = []
        with patch.object(engine.expr_eval, "evaluate", side_effect=AssertionError("evaluated")):
            result = engine.evaluate_spec_expression("(1 == 1) || (1 && 2)", stage_log=stages)
        self.assertEqual(result["status"], "error")
        self.assertNotIn("evaluate", stages)

    def test_scope_and_language_rejection(self):
        stages = []
        result = engine.evaluate_spec_expression("missing == 1", scope={}, stage_log=stages)
        self.assertEqual(result["status"], "error")
        self.assertNotIn("evaluate", stages)
        self.assertEqual(engine.evaluate_spec_expression("true", language="other")["status"], "unsupported")
        self.assertNotEqual(engine.evaluate_spec_expression("open('file')")["status"], "ok")
        self.assertEqual(engine.evaluate_spec_expression("a == 4097'b0")["status"], "limit")
