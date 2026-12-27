"""Compatibility module. Implementation lives in sael.review.review_comment_store."""
import sys
from sael.review import review_comment_store as _implementation

sys.modules[__name__] = _implementation
