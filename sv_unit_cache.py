"""Compatibility module. Implementation lives in sael.parsers.sv_unit_cache."""
import sys
from sael.parsers import sv_unit_cache as _implementation

sys.modules[__name__] = _implementation
