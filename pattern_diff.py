"""Compatibility module. Implementation lives in sael.verification.pattern_diff."""
import sys
from sael.verification import pattern_diff as _implementation

sys.modules[__name__] = _implementation
