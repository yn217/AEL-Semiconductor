"""Compatibility module. Implementation lives in sael.verification.pattern_to_uvm."""
import sys
from sael.verification import pattern_to_uvm as _implementation

sys.modules[__name__] = _implementation
