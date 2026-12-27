"""Compatibility module. Implementation lives in sael.review.reviews."""
import sys
from sael.review import reviews as _implementation

sys.modules[__name__] = _implementation
