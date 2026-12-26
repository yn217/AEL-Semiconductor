"""Compatibility module. Implementation lives in sael.verification.verification_impl_review."""
import sys
from sael.verification import verification_impl_review as _implementation

sys.modules[__name__] = _implementation
