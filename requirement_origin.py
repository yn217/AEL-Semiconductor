"""Compatibility module. Implementation lives in sael.traceability.requirement_origin."""
import sys
from sael.traceability import requirement_origin as _implementation

sys.modules[__name__] = _implementation
