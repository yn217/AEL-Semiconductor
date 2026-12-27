"""Compatibility module. Implementation lives in sael.analysis.gap_drafts."""
import sys
from sael.analysis import gap_drafts as _implementation

sys.modules[__name__] = _implementation
