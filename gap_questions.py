"""Compatibility module. Implementation lives in sael.analysis.gap_questions."""
import sys
from sael.analysis import gap_questions as _implementation

sys.modules[__name__] = _implementation
