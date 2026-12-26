"""Compatibility module. Implementation lives in sael.verification.coverage_sources. """
import sys
from sael.verification import coverage_sources as _implementation

sys.modules[__name__] = _implementation
