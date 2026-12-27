"""Compatibility module. Implementation lives in sael.review.gap_approval."""
import sys
from sael.review import gap_approval as _implementation

sys.modules[__name__] = _implementation
