"""Compatibility module. Implementation lives in sael.verification.verification_source_inventory."""
import sys
from sael.verification import verification_source_inventory as _implementation

sys.modules[__name__] = _implementation
