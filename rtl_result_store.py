"""Compatibility module. Implementation lives in sael.analysis.rtl_result_store."""
import sys
from sael.analysis import rtl_result_store as _implementation

sys.modules[__name__] = _implementation
