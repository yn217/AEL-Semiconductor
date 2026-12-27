"""Compatibility module. Implementation lives in sael.verification.evidence."""
import sys
from sael.verification import evidence as _implementation

sys.modules[__name__] = _implementation
