"""Compatibility module. Implementation lives in sael.parsers.sv_macros."""
import sys
from sael.parsers import sv_macros as _implementation

sys.modules[__name__] = _implementation
