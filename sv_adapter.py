"""Compatibility module. Implementation lives in sael.parsers.sv_adapter."""
import sys
from sael.parsers import sv_adapter as _implementation

sys.modules[__name__] = _implementation
