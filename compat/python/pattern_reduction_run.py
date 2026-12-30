"""Compatibility module. Implementation lives in sael.verification.pattern_reduction_run."""
import sys
from sael.verification import pattern_reduction_run as _implementation

sys.modules[__name__] = _implementation
