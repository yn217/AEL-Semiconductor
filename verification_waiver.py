"""Compatibility module. Implementation lives in sael.verification.verification_waiver."""
import sys
from sael.verification import verification_waiver as _implementation

sys.modules[__name__] = _implementation
