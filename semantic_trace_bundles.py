"""Compatibility module. Implementation lives in sael.traceability.semantic_trace_bundles."""
import sys
from sael.traceability import semantic_trace_bundles as _implementation

sys.modules[__name__] = _implementation
