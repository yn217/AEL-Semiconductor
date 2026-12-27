"""Compatibility module. Implementation lives in sael.combination.combination_preview."""
import sys
from sael.combination import combination_preview as _implementation

sys.modules[__name__] = _implementation
