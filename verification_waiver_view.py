"""Compatibility module. Implementation lives in sael.verification.verification_waiver_view."""
import sys
from sael.verification import verification_waiver_view as _implementation

sys.modules[__name__] = _implementation
