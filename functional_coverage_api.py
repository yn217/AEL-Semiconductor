"""Compatibility module. Implementation lives in sael.verification.functional_coverage_api."""
import sys
from sael.verification import functional_coverage_api as _implementation

sys.modules[__name__] = _implementation
