"""Compatibility module. Implementation lives in sael.analysis.spec_rtl_comparison."""
import sys
from sael.analysis import spec_rtl_comparison as _implementation

sys.modules[__name__] = _implementation
