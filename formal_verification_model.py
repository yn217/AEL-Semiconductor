"""Compatibility module. Implementation lives in sael.verification.formal_verification_model."""
import sys
from sael.verification import formal_verification_model as _implementation

sys.modules[__name__] = _implementation
