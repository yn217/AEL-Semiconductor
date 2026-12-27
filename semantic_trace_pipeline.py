"""Compatibility module. Implementation lives in sael.traceability.semantic_trace_pipeline."""
import sys
from sael.traceability import semantic_trace_pipeline as _implementation

sys.modules[__name__] = _implementation
