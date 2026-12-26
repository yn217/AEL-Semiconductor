"""Compatibility module. Implementation lives in sael.review.review_comments."""
import sys
from sael.review import review_comments as _implementation

sys.modules[__name__] = _implementation
