"""Compatibility module. Implementation lives in sael.review.decision_case_review."""
import sys
from sael.review import decision_case_review as _implementation

sys.modules[__name__] = _implementation
