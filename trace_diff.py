"""Compatibility module. Implementation lives in sael.traceability.trace_diff."""
import sys
from sael.traceability import trace_diff as _implementation

sys.modules[__name__] = _implementation
