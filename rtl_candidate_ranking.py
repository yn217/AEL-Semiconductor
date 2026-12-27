"""Compatibility module. Implementation lives in sael.analysis.rtl_candidate_ranking."""
import sys
from sael.analysis import rtl_candidate_ranking as _implementation

sys.modules[__name__] = _implementation
