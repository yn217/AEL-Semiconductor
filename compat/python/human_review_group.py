"""Compatibility module. Implementation lives in sael.review.human_review_group."""
import sys
from sael.review import human_review_group as _implementation

sys.modules[__name__] = _implementation
