"""Compatibility module. Implementation lives in sael.traceability.requirement_atom_store."""
import sys
from sael.traceability import requirement_atom_store as _implementation

sys.modules[__name__] = _implementation
