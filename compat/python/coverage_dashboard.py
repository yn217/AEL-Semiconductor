"""Compatibility module. Implementation lives in sael.verification.coverage_dashboard. """
import sys
from sael.verification import coverage_dashboard as _implementation

sys.modules[__name__] = _implementation
