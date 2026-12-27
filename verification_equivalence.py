"""Compatibility module. Implementation lives in sael.verification.verification_equivalence."""
import sys
from sael.verification import verification_equivalence as _implementation

sys.modules[__name__] = _implementation
