"""Compatibility module. Implementation lives in sael.verification.coverage_adapter."""
import sys
from sael.verification import coverage_adapter as _implementation

sys.modules[__name__] = _implementation
