"""Compatibility module. Implementation lives in sael.review.review_export."""
import sys
from sael.review import review_export as _implementation

sys.modules[__name__] = _implementation
