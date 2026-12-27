"""Compatibility module. Implementation lives in sael.verification.pattern_checkpoint."""
import sys
from sael.verification import pattern_checkpoint as _implementation

sys.modules[__name__] = _implementation
