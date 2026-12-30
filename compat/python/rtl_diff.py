"""Compatibility module. Implementation lives in sael.analysis.rtl_diff."""
import sys
from sael.analysis import rtl_diff as _implementation

sys.modules[__name__] = _implementation
