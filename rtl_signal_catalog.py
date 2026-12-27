"""Compatibility module. Implementation lives in sael.analysis.rtl_signal_catalog."""
import sys
from sael.analysis import rtl_signal_catalog as _implementation

sys.modules[__name__] = _implementation
