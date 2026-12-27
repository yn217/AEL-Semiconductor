"""Compatibility module. Implementation lives in sael.review.human_review_store."""
import sys
from sael.review import human_review_store as _implementation

sys.modules[__name__] = _implementation
