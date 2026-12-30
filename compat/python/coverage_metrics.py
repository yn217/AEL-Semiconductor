"""Compatibility module. Implementation lives in sael.verification.coverage_metrics."""
import sys
from sael.verification import coverage_metrics as _implementation

sys.modules[__name__] = _implementation
