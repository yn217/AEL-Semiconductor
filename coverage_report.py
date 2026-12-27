"""Compatibility module. Implementation lives in sael.verification.coverage_report."""
import sys
from sael.verification import coverage_report as _implementation

sys.modules[__name__] = _implementation
