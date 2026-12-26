"""Compatibility module. Implementation lives in sael.traceability.trace_graph."""
import sys
from sael.traceability import trace_graph as _implementation

sys.modules[__name__] = _implementation
