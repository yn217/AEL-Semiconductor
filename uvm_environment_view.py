"""Compatibility module. Implementation lives in sael.verification.uvm_environment_view."""
import sys
from sael.verification import uvm_environment_view as _implementation

sys.modules[__name__] = _implementation
