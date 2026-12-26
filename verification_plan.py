"""Compatibility module. Implementation lives in sael.verification.verification_plan."""
import sys
from sael.verification import verification_plan as _implementation

sys.modules[__name__] = _implementation
