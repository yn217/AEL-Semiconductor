"""Compatibility module. Implementation lives in sael.verification.functional_coverage."""
import sys
from sael.verification import functional_coverage as _implementation

sys.modules[__name__] = _implementation
