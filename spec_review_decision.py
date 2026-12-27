"""Compatibility module. Implementation lives in sael.review.spec_review_decision."""
import sys
from sael.review import spec_review_decision as _implementation

sys.modules[__name__] = _implementation
