"""Compatibility module. Implementation lives in sael.review.review_workbench."""
import sys
from sael.review import review_workbench as _implementation

sys.modules[__name__] = _implementation
