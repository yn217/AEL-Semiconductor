"""Compatibility module. Implementation lives in sael.analysis.rtl_candidate_search."""
import sys
from sael.analysis import rtl_candidate_search as _implementation

sys.modules[__name__] = _implementation
