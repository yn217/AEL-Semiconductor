"""Compatibility module. Implementation lives in sael.verification.coverage_delta."""
import sys
from sael.verification import coverage_delta as _implementation

sys.modules[__name__] = _implementation
