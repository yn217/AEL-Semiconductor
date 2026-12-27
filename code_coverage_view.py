"""Compatibility module. Implementation lives in sael.verification.code_coverage_view."""
import sys
from sael.verification import code_coverage_view as _implementation

sys.modules[__name__] = _implementation
