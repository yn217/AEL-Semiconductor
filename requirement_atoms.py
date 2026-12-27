"""Compatibility module. Implementation lives in sael.traceability.requirement_atoms."""
import sys
from sael.traceability import requirement_atoms as _implementation

sys.modules[__name__] = _implementation
