"""Compatibility module. Implementation lives in sael.verification.uvm_environment."""
import sys
from sael.verification import uvm_environment as _implementation

sys.modules[__name__] = _implementation
