"""90 §8.1 boundary for the existing specification expression engine.

Only explicitly identified specification text is passed to sael-expr-v1.
The caller supplies both the expression's profile and the active profile.
"""
from sael.core import expression_engine


def _result(status, code, message):
    return {"status": status, "diagnostics": [{"code": code, "message": message}]}


def evaluate_scoped_expression(text, *, source_kind, language, expression_profile,
                               active_profile, bindings=None, scope=None):
    """Route sources without interpreting M2 text or RTL as specification code."""
    if source_kind == "predicateText":
        return expression_engine.evaluate_predicate_text(text)
    if source_kind == "rtl":
        return expression_engine.evaluate_rtl_expression(text)
    if source_kind != "spec":
        return _result("unsupported", "SOURCE_KIND", "Unknown expression source kind")
    if not all(isinstance(p, str) and p.strip() for p in (expression_profile, active_profile)):
        return _result("unknown", "PROFILE_UNRESOLVED", "Expression profile is not established")
    if expression_profile != active_profile:
        return _result("unknown", "PROFILE_MISMATCH", "Expression and active profiles differ")
    return expression_engine.evaluate_spec_expression(text, bindings, language, scope)
