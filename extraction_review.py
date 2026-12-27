"""Compatibility module. Implementation lives in sael.review.extraction_review."""
import sys
from sael.review import extraction_review as _implementation

sys.modules[__name__] = _implementation
