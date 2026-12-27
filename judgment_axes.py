"""Compatibility module. Implementation lives in sael.review.judgment_axes."""
import sys
from sael.review import judgment_axes as _implementation

sys.modules[__name__] = _implementation
