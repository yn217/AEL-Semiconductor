"""Compatibility module. Implementation lives in sael.verification.coverage_resolution."""
import sys
from sael.verification import coverage_resolution as _implementation

sys.modules[__name__] = _implementation
