"""Compatibility module. Implementation lives in sael.traceability.semantic_trace_metrics."""
import sys
from sael.traceability import semantic_trace_metrics as _implementation

sys.modules[__name__] = _implementation
