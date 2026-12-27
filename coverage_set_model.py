"""Compatibility module. Implementation lives in sael.verification.coverage_set_model."""
import sys
from sael.verification import coverage_set_model as _implementation

sys.modules[__name__] = _implementation
