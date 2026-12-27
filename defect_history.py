"""Compatibility module. Implementation lives in sael.review.defect_history."""
import sys
from sael.review import defect_history as _implementation

sys.modules[__name__] = _implementation
