"""Compatibility module. Implementation lives in sael.combination.interaction_preview."""
import sys
from sael.combination import interaction_preview as _implementation

sys.modules[__name__] = _implementation
