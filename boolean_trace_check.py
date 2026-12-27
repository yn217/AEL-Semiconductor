"""Compatibility module. Implementation lives in sael.analysis.boolean_trace_check. """
import sys
from sael.analysis import boolean_trace_check as _implementation

sys.modules[__name__] = _implementation
