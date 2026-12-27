"""Compatibility module. Implementation lives in sael.verification.pattern_reduction."""
import sys
from sael.verification import pattern_reduction as _implementation

sys.modules[__name__] = _implementation
