"""Compatibility module. Implementation lives in sael.review.human_review."""
import sys
from sael.review import human_review as _implementation

sys.modules[__name__] = _implementation
