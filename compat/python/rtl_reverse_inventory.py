"""Compatibility module. Implementation lives in sael.analysis.rtl_reverse_inventory."""
import sys
from sael.analysis import rtl_reverse_inventory as _implementation

sys.modules[__name__] = _implementation
