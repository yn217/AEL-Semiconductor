"""Compatibility module. Implementation lives in sael.review.decision_rule_review."""
import sys
from sael.review import decision_rule_review as _implementation

sys.modules[__name__] = _implementation
