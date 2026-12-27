"""Compatibility module. Implementation lives in sael.analysis.gap_review."""
import sys
from sael.analysis import gap_review as _implementation

sys.modules[__name__] = _implementation
