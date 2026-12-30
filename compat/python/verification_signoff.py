"""Compatibility module. Implementation lives in sael.verification.verification_signoff."""
import sys
from sael.verification import verification_signoff as _implementation

sys.modules[__name__] = _implementation
