"""Compatibility module. Implementation lives in sael.traceability.requirement_source_check."""
import sys
from sael.traceability import requirement_source_check as _implementation

sys.modules[__name__] = _implementation
