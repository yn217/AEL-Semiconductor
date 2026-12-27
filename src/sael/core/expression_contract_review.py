"""Candidate §8.2 envelope checks using the existing expression data contract.

This checks supplied data only. It does not parse, infer, or evaluate an expression.
"""
from sael.core.expression_model import (tree_problems, context_problems, result_problems,
                                        context_identity)


def review_expression_envelope(node, context, result, expected_identity):
    """Check a supplied AST/context/result against a pinned snapshot and profile.

    Preserve the distinction between an observed four-state Bits value and an
    unknown result. No value is inferred from missing evidence.
    """
    problems = ([f'AST: {p}' for p in tree_problems(node)] +
                [f'Context: {p}' for p in context_problems(context)] +
                [f'Result: {p}' for p in result_problems(result)])
    if isinstance(context, dict) and context_identity(context) != tuple(expected_identity):
        problems.append('Context: snapshot or profile differs from the pinned identity')
    if isinstance(context, dict) and isinstance(result, dict) and context.get('inputDigest') != result.get('inputDigest'):
        problems.append('Result: input digest differs from context')
    return dict(valid=not problems, problems=problems, approval='none', executionPerformed=False)
