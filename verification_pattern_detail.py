"""Compatibility module. Implementation lives in sael.verification.verification_pattern_detail."""
import sys
from sael.verification import verification_pattern_detail as _implementation

sys.modules[__name__] = _implementation
