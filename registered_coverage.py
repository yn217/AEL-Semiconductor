"""Compatibility module. Implementation lives in sael.verification.registered_coverage."""
import sys
from sael.verification import registered_coverage as _implementation

sys.modules[__name__] = _implementation
