"""Compatibility module. Implementation lives in sael.parsers.sv_provenance."""
import sys
from sael.parsers import sv_provenance as _implementation

sys.modules[__name__] = _implementation
