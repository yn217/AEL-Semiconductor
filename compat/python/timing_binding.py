"""Compatibility module. Implementation lives in sael.analysis.timing_binding."""
import sys
from sael.analysis import timing_binding as _implementation

sys.modules[__name__] = _implementation
