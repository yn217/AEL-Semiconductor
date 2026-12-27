"""Compatibility module. Implementation lives in sael.traceability.reference_resolution."""
import sys
from sael.traceability import reference_resolution as _implementation

sys.modules[__name__] = _implementation
