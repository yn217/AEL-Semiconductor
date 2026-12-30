"""Compatibility module. Implementation lives in sael.verification.formal_verification_view."""
import sys
from sael.verification import formal_verification_view as _implementation

sys.modules[__name__] = _implementation
