"""Compatibility module. Implementation lives in sael.verification.pattern_to_sva."""
import sys
from sael.verification import pattern_to_sva as _implementation

sys.modules[__name__] = _implementation
