"""Compatibility module. Implementation lives in sael.combination.combination_index."""
import sys
from sael.combination import combination_index as _implementation

sys.modules[__name__] = _implementation
