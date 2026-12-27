"""Compatibility module. Implementation lives in sael.verification.uvm_environment_model."""
import sys
from sael.verification import uvm_environment_model as _implementation

sys.modules[__name__] = _implementation
